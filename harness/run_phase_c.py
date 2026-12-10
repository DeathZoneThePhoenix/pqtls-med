#!/usr/bin/env python3
"""
Phase C (O3 / RQ3) Comparative Evaluation Harness -> Deliverable D3 (v2 Corrected)
Corrections implemented:
  1. Redesigned N4 changing-network scenario (12 reconnects: Steps 0..5 N1 -> Steps 6..10 N3 -> Steps 11..12 N1)
     so that proactive refresh under favorable N1 in [S, H) can avoid costly mandatory refresh during impaired N3.
  2. Consistent policy clock accounting (sim_clock_sec = scheduled gaps + actual attempt elapsed time)
     with strictly independent ticket age (A_t) and last-verified-full-hybrid age (A_h).
  3. Full retry & per-attempt logging: every individual failed attempt and retry is recorded in
     <out_stem>_attempts.csv, and ALL durations/resources (TCP, TLS, App, TTFA, bytes, retrans, CPU, RSS)
     are accumulated faithfully in the step-level dataset.
  4. Ticket identity metadata (.meta) cleaned and bound to pqtls-server identically across all 5 policies.
"""

import argparse
import csv
import json
import math
import random
import statistics
import subprocess
import sys
import time
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path("controller").resolve()))
from pqtls_med import PQTLSMedController
from security_gate import SessionState

WORKLOADS = {
    "W1": {"container": "pqtls-w1", "payload_bytes": 256,  "gap_sec": 5.0},
    "W2": {"container": "pqtls-w2", "payload_bytes": 1024, "gap_sec": 15.0},
}
# Favorable (N1), Neutral/Moderate (N2), Unfavorable/Impaired (N3), Changing (N4)
NETWORKS = ["N1", "N2", "N3", "N4"]
POLICIES = ["B1", "B2", "B3", "P", "P_ablation"]
TICKET_PATH = "/tmp/phase_c_ticket.pem"
RECONNECTS_PER_SEQ = 12

CSV_FIELDS = [
    "seq_id", "seed", "workload", "network", "policy", "step", "net_applied",
    "timestamp_utc", "clock_mode", "sim_clock_sec", "action_chosen", "decision_reason",
    "score_full", "score_resume", "obs_rtt_ms", "obs_loss_pct", "obs_bw_mbps",
    "decision_time_ms", "fresh_hybrid_age_before_sec", "ticket_age_before_sec",
    "failed_attempts", "retries", "first_attempt_error", "policy_violation",
    "ok", "requested_groups", "negotiated_group", "cipher", "psk_mode",
    "payload_bytes", "ticket_presented", "ticket_identity_mismatch", "ticket_tampered",
    "verify_host", "session_reused", "ticket_received", "ticket_saved",
    "ticket_lifetime_sec", "ack_received",
    "tcp_connect_ms", "tls_handshake_ms", "app_exchange_ms",
    "ttfa_ms", "total_ttfa_ms",
    "tls_bytes_tx", "tls_bytes_rx", "tcp_retrans", "tcp_rtt_us",
    "cpu_user_ms", "cpu_sys_ms", "cpu_total_ms", "peak_rss_kb", "error",
]

ATTEMPT_FIELDS = [
    "seq_id", "seed", "workload", "network", "policy", "step", "net_applied",
    "attempt_num", "is_retry", "action_attempted", "timestamp_utc",
    "ok", "negotiated_group", "ticket_presented", "ticket_identity_mismatch",
    "session_reused", "ticket_received", "ack_received",
    "tcp_connect_ms", "tls_handshake_ms", "app_exchange_ms", "ttfa_ms",
    "tls_bytes_tx", "tls_bytes_rx", "tcp_retrans", "tcp_rtt_us",
    "cpu_user_ms", "cpu_sys_ms", "cpu_total_ms", "peak_rss_kb", "error",
]


def run_cmd(cmd):
    return subprocess.run(cmd, capture_output=True, text=True)


def set_netem(container, mode):
    res = run_cmd(["bash", "harness/netem.sh", container, mode])
    if res.returncode != 0:
        raise RuntimeError(f"netem failed ({container}, {mode}): {res.stderr.strip()}")


def net_for_step(network, step):
    """
    Redesigned N4 changing-network schedule (12 reconnects):
      - Steps 0..6  : Favorable N1 (5 ms, 0%, 20 Mbps) -> Step 6 hits midpoint u=0.5 (A_h=30s W1, 90s W2) under N1!
      - Steps 7..11 : Unfavorable/Impaired N3 (100 ms, 3%, 1 Mbps) -> B2/B3 hit H at Step 8 inside impaired N3!
      - Step  12    : Favorable N1 recovery.
    """
    if network != "N4":
        return network
    if step <= 6:
        return "N1"
    if step <= 11:
        return "N3"
    return "N1"


def run_hybrid_client(container, payload_bytes, use_ticket):
    cmd = [
        "docker", "exec", container, "/app/client",
        "--host", "pqtls-server",
        "--groups", "X25519MLKEM768",
        "--payload-bytes", str(payload_bytes),
        "--timeout-ms", "10000",
        "--ticket-out", TICKET_PATH,
    ]
    if use_ticket:
        cmd += ["--ticket-in", TICKET_PATH]

    t0 = time.monotonic()
    res = run_cmd(cmd)
    call_elapsed_ms = round((time.monotonic() - t0) * 1000.0, 3)
    out = res.stdout.strip()
    if out:
        try:
            m = json.loads(out.splitlines()[-1])
            if not m.get("ok") and float(m.get("ttfa_ms", 0.0)) <= 0.0:
                m["ttfa_ms"] = call_elapsed_ms
            return m
        except json.JSONDecodeError:
            pass
    return {
        "ok": False, "requested_groups": "X25519MLKEM768", "negotiated_group": "none",
        "cipher": "none", "psk_mode": "psk_ke", "payload_bytes": payload_bytes,
        "ticket_presented": use_ticket, "ticket_identity_mismatch": False,
        "verify_host": "pqtls-server", "session_reused": False,
        "ticket_received": False, "ticket_lifetime_sec": 0, "ack_received": False,
        "tcp_connect_ms": call_elapsed_ms, "tls_handshake_ms": 0.0, "app_exchange_ms": 0.0,
        "ttfa_ms": call_elapsed_ms, "tls_bytes_tx": 0, "tls_bytes_rx": 0, "tcp_retrans": 0,
        "tcp_rtt_us": 0, "cpu_user_ms": 0.0, "cpu_sys_ms": 0.0, "cpu_total_ms": 0.0,
        "peak_rss_kb": 0, "error": (res.stderr.strip() or "no client output"),
    }


def percentile(values, p):
    if not values:
        return 0.0
    s = sorted(values)
    k = (len(s) - 1) * (p / 100.0)
    lo, hi = math.floor(k), math.ceil(k)
    if lo == hi:
        return s[int(k)]
    return s[lo] + (s[hi] - s[lo]) * (k - lo)


def main():
    parser = argparse.ArgumentParser(description="Run PQTLS-Med Phase C evaluation v3 (D3)")
    parser.add_argument("--seeds", type=int, default=20)
    parser.add_argument("--out", default="results_v3/phase_c_eval.csv")
    parser.add_argument("--model", default="controller/frozen_model.json")
    parser.add_argument("--pacing", choices=["virtual", "real"], default="virtual",
                        help="virtual=scheduled virtual-clock simulation; real=real-time sleep pacing")
    args = parser.parse_args()

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    attempts_path = out_path.with_name(out_path.stem + "_attempts.csv")

    schedule = []
    for seed in range(1, args.seeds + 1):
        for w_idx, workload in enumerate(WORKLOADS):
            for n_idx, network in enumerate(NETWORKS):
                pols = POLICIES[:]
                random.Random(2000 + seed * 100 + w_idx * 10 + n_idx).shuffle(pols)
                for policy in pols:
                    schedule.append((seed, workload, network, policy))

    total_seqs = len(schedule)
    total_conns = total_seqs * (RECONNECTS_PER_SEQ + 1)
    print(f"[Phase C v2] Starting {total_seqs} sequences ({total_conns} scheduled TLS steps) -> {out_path}")
    t0 = time.monotonic()

    active_net = {"pqtls-w1": None, "pqtls-w2": None}
    stats_ttfa = defaultdict(list)
    stats_bytes = defaultdict(list)
    stats_fresh = defaultdict(list)
    stats_ok = defaultdict(lambda: [0, 0])
    stats_retries = defaultdict(int)
    stats_violations = defaultdict(int)

    try:
        with out_path.open("w", newline="") as f, attempts_path.open("w", newline="") as fa:
            writer = csv.DictWriter(f, fieldnames=CSV_FIELDS, extrasaction="ignore")
            writer.writeheader()
            att_writer = csv.DictWriter(fa, fieldnames=ATTEMPT_FIELDS, extrasaction="ignore")
            att_writer.writeheader()

            for seq_id, (seed, workload, network, policy) in enumerate(schedule, start=1):
                cfg = WORKLOADS[workload]
                container = cfg["container"]
                payload = cfg["payload_bytes"]
                gap_sec = cfg["gap_sec"]

                run_cmd(["docker", "exec", container, "rm", "-f", TICKET_PATH, TICKET_PATH + ".meta"])
                ctrl = PQTLSMedController(workload, policy, model_path=Path(args.model))
                state = SessionState(
                    ticket_path=TICKET_PATH,
                    has_usable_ticket=False,
                    ticket_peer_id="pqtls-server",
                    expected_peer_id="pqtls-server",
                    current_peer_id="pqtls-server",
                )

                # Consistent policy clock separating last FULL hybrid timestamp from last ticket timestamp
                sim_clock_sec = 0.0
                last_full_hybrid_time_sec = 0.0
                last_ticket_issued_time_sec = 0.0

                seq_bytes = 0
                seq_fresh_hybrids = 0

                for step in range(RECONNECTS_PER_SEQ + 1):
                    target_net = net_for_step(network, step)
                    if active_net[container] != target_net:
                        set_netem(container, target_net)
                        active_net[container] = target_net

                    if step > 0:
                        if args.pacing == "real":
                            time.sleep(gap_sec)
                        sim_clock_sec += gap_sec

                    # Consistently compute independent ages before decision
                    state.fresh_hybrid_age_sec = max(0.0, sim_clock_sec - last_full_hybrid_time_sec)
                    state.ticket_age_sec = max(0.0, sim_clock_sec - last_ticket_issued_time_sec) if state.has_usable_ticket else 0.0

                    age_h_before = state.fresh_hybrid_age_sec
                    age_t_before = state.ticket_age_sec
                    dec = ctrl.select_action(state)
                    ts_utc = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

                    # Attempt 1
                    m1 = run_hybrid_client(container, payload, use_ticket=(dec.action == "RESUME"))
                    att_writer.writerow({
                        "seq_id": seq_id, "seed": seed, "workload": workload,
                        "network": network, "policy": policy, "step": step,
                        "net_applied": target_net, "attempt_num": 1, "is_retry": False,
                        "action_attempted": dec.action, "timestamp_utc": ts_utc, **m1,
                    })

                    failed_attempts = 0
                    retries = 0
                    first_err = ""
                    m_final = dict(m1)

                    if not m1.get("ok"):
                        failed_attempts += 1
                        first_err = m1.get("error", "attempt_1_failed")
                        ctrl.ctx.update(m1)  # Feed failed attempt into passive loss estimator
                        retries = 1
                        ts_retry = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
                        m2 = run_hybrid_client(container, payload, use_ticket=False)
                        att_writer.writerow({
                            "seq_id": seq_id, "seed": seed, "workload": workload,
                            "network": network, "policy": policy, "step": step,
                            "net_applied": target_net, "attempt_num": 2, "is_retry": True,
                            "action_attempted": "FULL_RETRY", "timestamp_utc": ts_retry, **m2,
                        })
                        if not m2.get("ok"):
                            failed_attempts += 1
                        # Accumulate ALL elapsed durations and resource consumption across both attempts
                        m_final = dict(m2)
                        for fld in ("tcp_connect_ms", "tls_handshake_ms", "app_exchange_ms", "ttfa_ms",
                                    "cpu_user_ms", "cpu_sys_ms", "cpu_total_ms"):
                            m_final[fld] = round(float(m1.get(fld, 0.0)) + float(m2.get(fld, 0.0)), 3)
                        for fld in ("tls_bytes_tx", "tls_bytes_rx", "tcp_retrans"):
                            m_final[fld] = int(m1.get(fld, 0)) + int(m2.get(fld, 0))
                        m_final["peak_rss_kb"] = max(int(m1.get("peak_rss_kb", 0)), int(m2.get("peak_rss_kb", 0)))
                        ctrl.ctx.update(m2)
                    else:
                        ctrl.ctx.update(m1)

                    # Advance consistent policy clock by actual measured step duration
                    step_elapsed_sec = (float(m_final.get("ttfa_ms", 0.0)) + dec.decision_time_ms) / 1000.0
                    sim_clock_sec += step_elapsed_sec

                    violation = False
                    if m_final.get("ok"):
                        if m_final.get("negotiated_group") != "X25519MLKEM768":
                            violation = True
                        if m_final.get("session_reused") and age_h_before >= ctrl.hard_h:
                            violation = True

                    if m_final.get("ok") and m_final.get("negotiated_group") == "X25519MLKEM768":
                        if not m_final.get("session_reused"):
                            last_full_hybrid_time_sec = sim_clock_sec
                            state.fresh_hybrid_age_sec = 0.0
                            seq_fresh_hybrids += 1
                        if m_final.get("ticket_received"):
                            state.has_usable_ticket = True
                            state.ticket_origin_group = "X25519MLKEM768"
                            state.ticket_peer_id = "pqtls-server"
                            last_ticket_issued_time_sec = sim_clock_sec
                            state.ticket_age_sec = 0.0
                            state.ticket_lifetime_sec = float(m_final.get("ticket_lifetime_sec", 0))

                    total_ttfa = round(float(m_final.get("ttfa_ms", 0.0)) + dec.decision_time_ms, 3)
                    seq_bytes += int(m_final.get("tls_bytes_tx", 0)) + int(m_final.get("tls_bytes_rx", 0))

                    writer.writerow({
                        "seq_id": seq_id, "seed": seed, "workload": workload,
                        "network": network, "policy": policy, "step": step,
                        "net_applied": target_net, "timestamp_utc": ts_utc,
                        "clock_mode": "real_monotonic" if args.pacing == "real" else "virtual_scheduled",
                        "sim_clock_sec": round(sim_clock_sec, 3),
                        "action_chosen": dec.action, "decision_reason": dec.reason,
                        "score_full": round(dec.score_full, 3),
                        "score_resume": round(dec.score_resume, 3),
                        "obs_rtt_ms": round(dec.obs_rtt_ms, 3),
                        "obs_loss_pct": round(dec.obs_loss_pct, 3),
                        "obs_bw_mbps": round(dec.obs_bw_mbps, 3),
                        "decision_time_ms": round(dec.decision_time_ms, 4),
                        "fresh_hybrid_age_before_sec": round(age_h_before, 3),
                        "ticket_age_before_sec": round(age_t_before, 3),
                        "failed_attempts": failed_attempts, "retries": retries,
                        "first_attempt_error": first_err, "policy_violation": violation,
                        **m_final, "total_ttfa_ms": total_ttfa,
                    })

                    key = (network, policy)
                    if step > 0:
                        stats_ok[key][1] += 1
                        stats_retries[key] += retries
                        if m_final.get("ok"):
                            stats_ok[key][0] += 1
                            stats_ttfa[key].append(total_ttfa)
                        if violation:
                            stats_violations[key] += 1

                stats_bytes[(network, policy)].append(seq_bytes)
                stats_fresh[(network, policy)].append(seq_fresh_hybrids)
                f.flush()
                fa.flush()

                if seq_id % 20 == 0 or seq_id == total_seqs:
                    elapsed = time.monotonic() - t0
                    eta_min = ((elapsed / seq_id) * (total_seqs - seq_id)) / 60.0
                    print(f"  Progress: {seq_id}/{total_seqs} seqs ({seq_id*100/total_seqs:.1f}%) | elapsed {elapsed/60:.1f}m | ETA {eta_min:.1f}m", flush=True)
    finally:
        for c in ("pqtls-w1", "pqtls-w2"):
            run_cmd(["bash", "harness/netem.sh", c, "clear"])

    print("\n=== Phase C v2 Quick Summary (Reconnect Steps 1..12, Combined W1+W2) ===")
    print(f"{'Net':<4} {'Policy':<11} {'Med TTFA':>9} {'p95 TTFA':>9} {'Seq Bytes':>10} {'Fresh/Seq':>10} {'Retries':>8} {'OK%':>7} {'Viol':>5}")
    for net in NETWORKS:
        for pol in POLICIES:
            k = (net, pol)
            vals = stats_ttfa[k]
            med = statistics.median(vals) if vals else 0.0
            p95 = percentile(vals, 95) if vals else 0.0
            avg_b = statistics.mean(stats_bytes[k]) if stats_bytes[k] else 0.0
            avg_f = statistics.mean(stats_fresh[k]) if stats_fresh[k] else 0.0
            ok_c, tot_c = stats_ok[k]
            ok_pct = (100.0 * ok_c / tot_c) if tot_c else 0.0
            print(f"{net:<4} {pol:<11} {med:>9.2f} {p95:>9.2f} {avg_b:>10.0f} {avg_f:>10.2f} {stats_retries[k]:>8} {ok_pct:>6.2f}% {stats_violations[k]:>5}")
    print(f"\nSaved Phase C v2 datasets to: {out_path} and {attempts_path}")


if __name__ == "__main__":
    main()
