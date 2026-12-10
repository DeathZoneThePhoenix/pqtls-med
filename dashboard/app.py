#!/usr/bin/env python3
"""
PQTLS-Med Interactive Testbed Dashboard (v3 — Audit-Corrected)
Fixes:
  - V2-03: Single pinned model path (controller/frozen_model.json) used uniformly across overview, decide, and sim.
  - V2-05: 12 reconnects + redesigned N4 (Steps 0..6 N1 -> 7..11 N3 -> 12 N1) matching Phase C;
           honest failed/partial_failure job status whenever live TLS connections fail.
  - F15/F16: Per-job isolated ticket paths (/tmp/ui_t_<job>_<pol>.pem), explicit 15s SSH timeouts,
             and structured HTTP 400 error responses on malformed JSON.
"""

import csv
import json
import random
import socket
import subprocess
import sys
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "controller"))

from pqtls_med import PQTLSMedController  # noqa: E402
from security_gate import SessionState    # noqa: E402

MODEL_PATH = ROOT / "controller/frozen_model.json"
JOBS = {}
JOBS_LOCK = threading.Lock()


def read_csv_rows(rel_path):
    p = ROOT / rel_path
    if not p.exists():
        return []
    with p.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def check_vm_ssh():
    try:
        with socket.create_connection(("127.0.0.1", 2222), timeout=0.6):
            return True
    except OSError:
        return False


def run_simulation_job(job_id, cfg):
    """Runs a 12-reconnect synthetic workload sequence matching Phase C v3 with live progress."""
    def update(**kwargs):
        with JOBS_LOCK:
            JOBS[job_id].update(kwargs)

    def log(msg):
        with JOBS_LOCK:
            JOBS[job_id]["logs"].append(f"[{time.strftime('%H:%M:%S')}] {msg}")

    try:
        mode = cfg.get("exec_mode", "offline")
        workload = cfg.get("workload", "W1")
        if workload not in ("W1", "W2"):
            workload = "W1"
        payload_bytes = int(cfg.get("payload_bytes", 256))
        gap_sec = float(cfg.get("gap_sec", 5.0))
        soft_s = float(cfg.get("soft_s", 20.0))
        hard_h = float(cfg.get("hard_h", 40.0))
        net_mode = cfg.get("net_mode", "N4")
        custom_rtt = float(cfg.get("rtt_ms", 50.0))
        custom_loss = float(cfg.get("loss_pct", 1.0))
        custom_bw = float(cfg.get("bw_mbps", 5.0))
        policies = cfg.get("policies", ["B1", "B2", "B3", "P", "P_ablation"])

        net_presets = {
            "N1": (5.0, 0.0, 20.0),
            "N2": (50.0, 1.0, 5.0),
            "N3": (100.0, 3.0, 1.0),
        }

        def net_params_for(step):
            # Matches Phase C v3 N4 schedule: Steps 0..6 N1 -> Steps 7..11 N3 -> Step 12 N1
            if net_mode == "N4":
                if step <= 6:
                    return ("N1", 5.0, 0.0, 20.0)
                elif step <= 11:
                    return ("N3", 100.0, 3.0, 1.0)
                return ("N1", 5.0, 0.0, 20.0)
            if net_mode in net_presets:
                r, l, b = net_presets[net_mode]
                return (net_mode, r, l, b)
            return ("Custom", custom_rtt, custom_loss, custom_bw)

        use_live = (mode == "live") and check_vm_ssh()
        if mode == "live" and not use_live:
            log("VM SSH (127.0.0.1:2222) not reachable — switching cleanly to Offline Empirical Model Mode.")

        n_steps = 13  # 1 origin + 12 reconnects (matching Phase C v3)
        total_steps = len(policies) * n_steps
        done_steps = 0
        rng = random.Random(int(cfg.get("seed", 42)))

        update(status="running", progress=2, current_step="Initializing security gate & pinned cost model")
        log(f"Starting workload: payload={payload_bytes}B, gap={gap_sec}s, S={soft_s}s, H={hard_h}s, net={net_mode}, steps=0..12, mode={'LIVE_VM' if use_live else 'OFFLINE_MODEL'}")

        policy_results = {}
        step_trace_p = []
        total_ok = 0
        total_failed = 0

        for pol in policies:
            ctrl = PQTLSMedController(workload, pol, model_path=MODEL_PATH)
            ctrl.soft_s = soft_s
            ctrl.hard_h = hard_h
            ticket_path = f"/tmp/ui_t_{job_id}_{pol}.pem"
            state = SessionState(ticket_path=ticket_path, has_usable_ticket=False)

            if use_live:
                container = "pqtls-w1" if workload == "W1" else "pqtls-w2"
                try:
                    subprocess.run(
                        ["ssh", "-o", "ConnectTimeout=5", "-p", "2222", "deathzone@127.0.0.1",
                         f"sudo docker exec {container} rm -f {ticket_path} {ticket_path}.meta"],
                        capture_output=True, text=True, timeout=15,
                    )
                except subprocess.TimeoutExpired:
                    pass

            ttfas = []
            total_bytes = 0
            fresh_count = 0
            violations = 0
            pol_ok = 0
            pol_fail = 0
            dec_times = []

            log(f"Evaluating policy {pol} (1 origin + 12 reconnects)...")
            for step in range(n_steps):
                net_lbl, rtt, loss, bw = net_params_for(step)
                if step > 0:
                    state.fresh_hybrid_age_sec += gap_sec
                    state.ticket_age_sec += gap_sec

                age_before = state.fresh_hybrid_age_sec
                dec = ctrl.select_action(state)
                dec_times.append(dec.decision_time_ms)

                if use_live:
                    container = "pqtls-w1" if workload == "W1" else "pqtls-w2"
                    cmd_str = (
                        f"cd ~/pqtls-med && sudo bash harness/netem.sh {container} custom {rtt} {loss} {bw} >/dev/null 2>&1 && "
                        f"sudo docker exec {container} /app/client --host pqtls-server --groups X25519MLKEM768 "
                        f"--payload-bytes {payload_bytes} --timeout-ms 10000 --ticket-out {ticket_path}"
                        + (f" --ticket-in {ticket_path}" if dec.action == "RESUME" else "")
                    )
                    t_call0 = time.monotonic()
                    try:
                        res = subprocess.run(
                            ["ssh", "-o", "ConnectTimeout=5", "-p", "2222", "deathzone@127.0.0.1", cmd_str],
                            capture_output=True, text=True, timeout=15,
                        )
                        call_elapsed_ms = round((time.monotonic() - t_call0) * 1000.0, 3)
                        m = None
                        if res.stdout.strip():
                            try:
                                m = json.loads(res.stdout.strip().splitlines()[-1])
                            except json.JSONDecodeError:
                                m = None
                        if not m:
                            m = {
                                "ok": False, "negotiated_group": "none", "session_reused": False,
                                "ticket_received": False, "ticket_lifetime_sec": 0,
                                "ttfa_ms": call_elapsed_ms, "tls_bytes_tx": 0, "tls_bytes_rx": 0,
                                "tcp_rtt_us": 0, "tcp_retrans": 0, "tls_handshake_ms": call_elapsed_ms,
                                "error": (res.stderr.strip() or f"live client exited with code {res.returncode}"),
                            }
                    except subprocess.TimeoutExpired:
                        call_elapsed_ms = round((time.monotonic() - t_call0) * 1000.0, 3)
                        m = {
                            "ok": False, "negotiated_group": "none", "session_reused": False,
                            "ticket_received": False, "ticket_lifetime_sec": 0,
                            "ttfa_ms": call_elapsed_ms, "tls_bytes_tx": 0, "tls_bytes_rx": 0,
                            "tcp_rtt_us": 0, "tcp_retrans": 0, "tls_handshake_ms": call_elapsed_ms,
                            "error": "SSH/live execution timed out (15s)",
                        }
                    if not m.get("ok"):
                        log(f"LIVE FAILURE [{pol} step {step}]: {m.get('error', 'unknown error')} ({m.get('ttfa_ms', 0)} ms)")
                else:
                    t_full, t_res = ctrl._predict_costs(rtt, loss, bw)
                    base_t = t_full if dec.action == "FULL" else t_res
                    retrans = 0
                    if loss > 0 and rng.random() < (loss / 100.0) * (2.6 if dec.action == "FULL" else 1.1):
                        retrans = 1
                        base_t += max(200.0, 2.2 * rtt)
                    ttfa = max(4.0, base_t + rng.gauss(0.0, max(0.8, 0.03 * base_t)))
                    extra_payload = max(0, payload_bytes - 256)
                    tx_b = (1782 if dec.action == "FULL" else 900) + extra_payload
                    rx_b = 2233 if dec.action == "FULL" else 1659
                    m = {
                        "ok": True, "negotiated_group": "X25519MLKEM768",
                        "session_reused": (dec.action == "RESUME"),
                        "ticket_received": True, "ticket_lifetime_sec": 300.0,
                        "ttfa_ms": round(ttfa, 2),
                        "tls_bytes_tx": tx_b, "tls_bytes_rx": rx_b,
                        "tcp_rtt_us": int(max(1000, (rtt + rng.gauss(0, 0.4)) * 1000)),
                        "tcp_retrans": retrans,
                        "tls_handshake_ms": round(max(2.0, rtt + (8.0 if dec.action == "FULL" else 3.0) + (tx_b + rx_b) * 8.0 / (bw * 1000.0)), 2),
                    }
                    time.sleep(0.035)

                ctrl.ctx.update(m)
                if m.get("ok"):
                    pol_ok += 1
                    total_ok += 1
                    if m.get("session_reused") and age_before >= hard_h:
                        violations += 1
                    if not m.get("session_reused") and m.get("negotiated_group") == "X25519MLKEM768":
                        state.fresh_hybrid_age_sec = 0.0
                        fresh_count += 1
                    if m.get("ticket_received"):
                        state.has_usable_ticket = True
                        state.ticket_origin_group = "X25519MLKEM768"
                        state.ticket_peer_id = "pqtls-server"
                        state.ticket_age_sec = 0.0
                        state.ticket_lifetime_sec = float(m.get("ticket_lifetime_sec", 300.0))
                else:
                    pol_fail += 1
                    total_failed += 1

                total_bytes += int(m.get("tls_bytes_tx", 0)) + int(m.get("tls_bytes_rx", 0))
                if step > 0 and m.get("ok"):
                    ttfas.append(round(float(m.get("ttfa_ms", 0.0)) + dec.decision_time_ms, 2))
                if pol == "P":
                    step_trace_p.append({
                        "step": step, "net": net_lbl,
                        "action": dec.action if m.get("ok") else f"{dec.action} (FAILED)",
                        "reason": dec.reason if m.get("ok") else f"ERROR: {m.get('error', 'failed')}",
                        "ttfa_ms": round(float(m.get("ttfa_ms", 0.0)), 2),
                        "age_before": round(age_before, 1),
                        "bytes": int(m.get("tls_bytes_tx", 0)) + int(m.get("tls_bytes_rx", 0)),
                    })

                done_steps += 1
                pct = int(5 + 93 * (done_steps / total_steps))
                update(progress=pct, current_step=f"Policy {pol} — Step {step}/12 ({net_lbl}: {dec.action})")

            s_ttfas = sorted(ttfas)
            med = s_ttfas[len(s_ttfas) // 2] if s_ttfas else 0.0
            p95 = s_ttfas[min(len(s_ttfas) - 1, int(round(0.95 * (len(s_ttfas) - 1))))] if s_ttfas else 0.0
            policy_results[pol] = {
                "policy": pol, "med_ttfa_ms": round(med, 2), "p95_ttfa_ms": round(p95, 2),
                "seq_bytes": total_bytes, "fresh_hybrids": fresh_count,
                "avg_decision_ms": round(sum(dec_times) / max(len(dec_times), 1), 4),
                "ok_count": pol_ok, "failed_count": pol_fail, "violations": violations,
            }

        if use_live:
            try:
                subprocess.run(
                    ["ssh", "-o", "ConnectTimeout=5", "-p", "2222", "deathzone@127.0.0.1",
                     f"cd ~/pqtls-med && sudo bash harness/netem.sh pqtls-w1 clear && sudo bash harness/netem.sh pqtls-w2 clear && "
                     f"sudo docker exec pqtls-w1 rm -f /tmp/ui_t_{job_id}_* && sudo docker exec pqtls-w2 rm -f /tmp/ui_t_{job_id}_*"],
                    capture_output=True, timeout=15,
                )
            except subprocess.TimeoutExpired:
                pass

        # Honest terminal status (V2-05): never report verified success when live connections failed
        if total_failed == 0:
            final_status = "done"
            step_msg = "Completed"
            log(f"Simulation complete: {total_ok}/{total_steps} connections succeeded, 0 failures, 0 security violations.")
        elif total_ok == 0:
            final_status = "failed"
            step_msg = f"Failed ({total_failed}/{total_steps} connections failed)"
            log(f"JOB FAILED: 0/{total_steps} connections succeeded ({total_failed} failures). No verified measurements.")
        else:
            final_status = "partial_failure"
            step_msg = f"Partial failure ({total_ok}/{total_steps} OK, {total_failed} failed)"
            log(f"PARTIAL FAILURE: {total_ok}/{total_steps} connections succeeded, {total_failed} failed.")

        update(
            status=final_status, progress=100, current_step=step_msg,
            result={
                "mode": "LIVE_VM" if use_live else "OFFLINE_MODEL",
                "total_ok": total_ok, "total_failed": total_failed,
                "summary": list(policy_results.values()), "trace_p": step_trace_p,
            },
        )
    except Exception as exc:
        log(f"Error: {exc}")
        update(status="error", current_step=f"Error: {exc}")


class DashboardHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def _send_json(self, obj, code=200):
        raw = json.dumps(obj).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path in ("/", "/index.html"):
            html = (ROOT / "dashboard/index.html").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)
            return

        if parsed.path == "/api/overview":
            sec_p = ROOT / "results_v3/security_compliance.json"
            if not sec_p.exists():
                sec_p = ROOT / "results_v2/security_compliance.json"
            sec = json.loads(sec_p.read_text(encoding="utf-8")) if sec_p.exists() else []
            model = json.loads(MODEL_PATH.read_text(encoding="utf-8")) if MODEL_PATH.exists() else {}
            self._send_json({
                "vm_ssh_online": check_vm_ssh(),
                "phase_a": read_csv_rows("analysis/outputs_v3/phase_a_summary.csv") or read_csv_rows("analysis/outputs_v2/phase_a_summary.csv"),
                "phase_b": read_csv_rows("analysis/outputs_v3/phase_b_sensitivity.csv") or read_csv_rows("analysis/outputs_v2/phase_b_sensitivity.csv"),
                "phase_c": read_csv_rows("analysis/outputs_v3/phase_c_summary.csv") or read_csv_rows("analysis/outputs_v2/phase_c_summary.csv"),
                "security_audit": sec,
                "frozen_model": model,
            })
            return

        if parsed.path.startswith("/api/sim/status/"):
            job_id = parsed.path.split("/")[-1]
            with JOBS_LOCK:
                job = JOBS.get(job_id)
            if not job:
                self._send_json({"error": "Job not found"}, 404)
            else:
                self._send_json(job)
            return

        self._send_json({"error": "Not found"}, 404)

    def do_POST(self):
        parsed = urlparse(self.path)
        length = int(self.headers.get("Content-Length", "0"))
        try:
            body = json.loads(self.rfile.read(length).decode("utf-8")) if length else {}
            if not isinstance(body, dict):
                raise ValueError("JSON root must be an object")
        except (json.JSONDecodeError, UnicodeDecodeError, ValueError) as exc:
            self._send_json({"error": f"Invalid JSON payload: {exc}"}, 400)
            return

        if parsed.path == "/api/decide":
            workload = body.get("workload", "W1")
            if workload not in ("W1", "W2"):
                self._send_json({"error": f"Unsupported workload: {workload}"}, 400)
                return
            policy = body.get("policy", "P")
            ctrl = PQTLSMedController(workload, policy, model_path=MODEL_PATH)
            if "soft_s" in body:
                ctrl.soft_s = float(body["soft_s"])
            if "hard_h" in body:
                ctrl.hard_h = float(body["hard_h"])
            ctrl.ctx.initialized = True
            ctrl.ctx.rtt_ms = float(body.get("rtt_ms", 5.0))
            ctrl.ctx.loss_pct = float(body.get("loss_pct", 0.0))
            ctrl.ctx.bw_mbps = float(body.get("bw_mbps", 20.0))

            state = SessionState(
                ticket_path="/tmp/t.pem",
                has_usable_ticket=not bool(body.get("fault_no_ticket", False)),
                ticket_origin_group="X25519" if body.get("fault_non_hybrid", False) else "X25519MLKEM768",
                ticket_peer_id="pqtls-server",
                ticket_age_sec=float(body.get("ticket_age_sec", 5.0)),
                ticket_lifetime_sec=float(body.get("ticket_lifetime_sec", 300.0)),
                fresh_hybrid_age_sec=float(body.get("fresh_hybrid_age_sec", 30.0)),
                expected_peer_id="pqtls-server",
                current_peer_id="rogue-server" if body.get("fault_peer_changed", False) else "pqtls-server",
                auth_epoch=2 if body.get("fault_auth_changed", False) else 1,
                ticket_auth_epoch=1,
                reauth_required=bool(body.get("fault_reauth", False)),
            )
            dec = ctrl.select_action(state)
            t_full, t_res = ctrl._predict_costs(ctrl.ctx.rtt_ms, ctrl.ctx.loss_pct, ctrl.ctx.bw_mbps)
            u = max(0.0, (state.fresh_hybrid_age_sec - ctrl.soft_s) / max(ctrl.hard_h - ctrl.soft_s, 1e-6))
            penalty = ctrl.lam * (u ** 2)
            self._send_json({
                "action": dec.action,
                "reason": dec.reason,
                "gate_triggered": dec.reason.startswith("gate:"),
                "score_full": round(t_full, 2),
                "score_resume": round(t_res + penalty, 2),
                "t_full": round(t_full, 2),
                "t_resume": round(t_res, 2),
                "penalty": round(penalty, 2),
                "decision_time_ms": round(dec.decision_time_ms, 4),
                "soft_s": ctrl.soft_s,
                "hard_h": ctrl.hard_h,
            })
            return

        if parsed.path == "/api/sim/start":
            job_id = str(uuid.uuid4())[:8]
            with JOBS_LOCK:
                JOBS[job_id] = {
                    "job_id": job_id, "status": "queued", "progress": 0,
                    "current_step": "Queued...", "logs": [], "result": None,
                }
            t = threading.Thread(target=run_simulation_job, args=(job_id, body), daemon=True)
            t.start()
            self._send_json({"job_id": job_id})
            return

        self._send_json({"error": "Not found"}, 404)


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8080
    server = ThreadingHTTPServer(("127.0.0.1", port), DashboardHandler)
    print(f"PQTLS-Med Dashboard running at http://127.0.0.1:{port} (model: {MODEL_PATH.name})")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nDashboard stopped.")


if __name__ == "__main__":
    main()
