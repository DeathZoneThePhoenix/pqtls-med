#!/usr/bin/env python3
"""
Phase C (O3 / RQ3) Comparative Evaluation Harness -> Deliverable D3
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
NETWORKS = ["N1", "N2", "N3", "N4"]
POLICIES = ["B1", "B2", "B3", "P", "P_ablation"]
TICKET_PATH = "/tmp/phase_c_ticket.pem"
RECONNECTS_PER_SEQ = 10

CSV_FIELDS = [
    "seq_id", "seed", "workload", "network", "policy", "step", "net_applied",
    "timestamp_utc", "action_chosen", "decision_reason",
    "score_full", "score_resume", "obs_rtt_ms", "obs_loss_pct", "obs_bw_mbps",
    "decision_time_ms", "fresh_hybrid_age_before_sec", "ticket_age_before_sec",
    "retries", "policy_violation",
    "ok", "requested_groups", "negotiated_group", "cipher", "psk_mode",
    "payload_bytes", "ticket_presented", "session_reused",
    "ticket_received", "ticket_lifetime_sec", "ack_received",
    "tcp_connect_ms", "tls_handshake_ms", "app_exchange_ms",
    "ttfa_ms", "total_ttfa_ms",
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
    if network != "N4":
        return network
    if step <= 2:
        return "N1"
    if step <= 6:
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

    res = run_cmd(cmd)
    out = res.stdout.strip()
    if out:
        try:
            return json.loads(out.splitlines()[-1])
        except json.JSONDecodeError:
            pass
    return {
        "ok": False, "requested_groups": "X25519MLKEM768", "negotiated_group": "none",
        "cipher": "none", "psk_mode": "psk_ke", "payload_bytes": payload_bytes,
        "ticket_presented": use_ticket, "session_reused": False,
        "ticket_received": False, "ticket_lifetime_sec": 0, "ack_received": False,
        "tcp_connect_ms": 0.0, "tls_handshake_ms": 0.0, "app_exchange_ms": 0.0,
        "ttfa_ms": 0.0, "tls_bytes_tx": 0, "tls_bytes_rx": 0, "tcp_retrans": 0,
        "tcp_rtt_us": 0, "cpu_user_ms": 0.0, "cpu_sys_ms": 0.0, "cpu_total_ms": 0.0,
        "peak_rss_kb": 0, "error": (res.stderr.strip() or "no client output"),
    }


def percentile(values, p):
    if not values:
        return 0.0
    s = sorted(values)
    k = (len(s) - 1) * (p / 100.0)
    lo = math.floor(k)
    hi = math.ceil(k)
    if lo == hi:
        return s[int(k)]
    return s[lo] + (s[hi] - s[lo]) * (k - lo)


def main():
    parser = argparse.ArgumentParser(description="Run PQTLS-Med Phase C evaluation (D3)")
    parser.add_argument("--seeds", type=int, default=20)
    parser.add_argument("--out", default="results/phase_c_eval.csv")
    args = parser.parse_args()

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)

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
    print(f"[Phase C] Starting {total_seqs} sequences ({total_conns} TLS connections) -> {out_path}")
    t0 = time.monotonic()

    active_net = {"pqtls-w1": None, "pqtls-w2": None}
    stats_ttfa = defaultdict(list)
    stats_bytes = defaultdict(list)
    stats_fresh = defaultdict(list)
    stats_ok = defaultdict(lambda: [0, 0])
    stats_violations = defaultdict(int)

    try:
        with out_path.open("w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=CSV_FIELDS)
            writer.writeheader()

            for seq_id, (seed, workload, network, policy) in enumerate(schedule, start=1):
                cfg = WORKLOADS[workload]
                container = cfg["container"]
                payload = cfg["payload_bytes"]
                gap_sec = cfg["gap_sec"]

                run_cmd(["docker", "exec", container, "rm", "-f", TICKET_PATH])
                ctrl = PQTLSMedController(workload, policy)
                state = SessionState(ticket_path=TICKET_PATH, has_usable_ticket=False)
                seq_bytes = 0
                seq_fresh_hybrids = 0

                for step in range(RECONNECTS_PER_SEQ + 1):
                    target_net = net_for_step(network, step)
                    if active_net[container] != target_net:
                        set_netem(container, target_net)
                        active_net[container] = target_net

                    if step > 0:
                        state.fresh_hybrid_age_sec += gap_sec
                        state.ticket_age_sec += gap_sec

                    age_h_before = state.fresh_hybrid_age_sec
                    age_t_before = state.ticket_age_sec
                    dec = ctrl.select_action(state)
                    ts_utc = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

                    retries = 0
                    m = run_hybrid_client(container, payload, use_ticket=(dec.action == "RESUME"))
                    if not m.get("ok"):
                        retries = 1
                        m_r = run_hybrid_client(container, payload, use_ticket=False)
                        m_r["ttfa_ms"] = round(float(m.get("ttfa_ms", 0.0)) + float(m_r.get("ttfa_ms", 0.0)), 3)
                        m_r["tls_bytes_tx"] = int(m.get("tls_bytes_tx", 0)) + int(m_r.get("tls_bytes_tx", 0))
                        m_r["tls_bytes_rx"] = int(m.get("tls_bytes_rx", 0)) + int(m_r.get("tls_bytes_rx", 0))
                        m_r["tcp_retrans"] = int(m.get("tcp_retrans", 0)) + int(m_r.get("tcp_retrans", 0))
                        m_r["cpu_total_ms"] = round(float(m.get("cpu_total_ms", 0.0)) + float(m_r.get("cpu_total_ms", 0.0)), 3)
                        m = m_r

                    ctrl.ctx.update(m)

                    violation = False
                    if m.get("ok"):
                        if m.get("negotiated_group") != "X25519MLKEM768":
                            violation = True
                        if m.get("session_reused") and age_h_before >= ctrl.hard_h:
                            violation = True

                    if m.get("ok") and m.get("negotiated_group") == "X25519MLKEM768":
                        if not m.get("session_reused"):
                            state.fresh_hybrid_age_sec = 0.0
                            seq_fresh_hybrids += 1
                        if m.get("ticket_received"):
                            state.has_usable_ticket = True
                            state.ticket_origin_group = "X25519MLKEM768"
                            state.ticket_age_sec = 0.0
                            state.ticket_lifetime_sec = float(m.get("ticket_lifetime_sec", 0))

                    total_ttfa = round(float(m.get("ttfa_ms", 0.0)) + dec.decision_time_ms, 3)
                    seq_bytes += int(m.get("tls_bytes_tx", 0)) + int(m.get("tls_bytes_rx", 0))

                    writer.writerow({
                        "seq_id": seq_id, "seed": seed, "workload": workload,
                        "network": network, "policy": policy, "step": step,
                        "net_applied": target_net, "timestamp_utc": ts_utc,
                        "action_chosen": dec.action, "decision_reason": dec.reason,
                        "score_full": round(dec.score_full, 3),
                        "score_resume": round(dec.score_resume, 3),
                        "obs_rtt_ms": round(dec.obs_rtt_ms, 3),
                        "obs_loss_pct": round(dec.obs_loss_pct, 3),
                        "obs_bw_mbps": round(dec.obs_bw_mbps, 3),
                        "decision_time_ms": round(dec.decision_time_ms, 4),
                        "fresh_hybrid_age_before_sec": round(age_h_before, 2),
                        "ticket_age_before_sec": round(age_t_before, 2),
                        "retries": retries, "policy_violation": violation,
                        **m, "total_ttfa_ms": total_ttfa,
                    })

                    key = (network, policy)
                    if step > 0:
                        stats_ok[key][1] += 1
                        if m.get("ok"):
                            stats_ok[key][0] += 1
                            stats_ttfa[key].append(total_ttfa)
                        if violation:
                            stats_violations[key] += 1

                stats_bytes[(network, policy)].append(seq_bytes)
                stats_fresh[(network, policy)].append(seq_fresh_hybrids)
                f.flush()

                if seq_id % 20 == 0 or seq_id == total_seqs:
                    elapsed = time.monotonic() - t0
                    eta_min = ((elapsed / seq_id) * (total_seqs - seq_id)) / 60.0
                    print(f"  Progress: {seq_id}/{total_seqs} seqs ({seq_id*100/total_seqs:.1f}%) | elapsed {elapsed/60:.1f}m | ETA {eta_min:.1f}m", flush=True)
    finally:
        for c in ("pqtls-w1", "pqtls-w2"):
            run_cmd(["bash", "harness/netem.sh", c, "clear"])

    print("\n=== Phase C Quick Summary (Reconnect Steps 1..10, Combined W1+W2) ===")
    print(f"{'Net':<4} {'Policy':<11} {'Med TTFA':>9} {'p95 TTFA':>9} {'Seq Bytes':>10} {'Fresh/Seq':>10} {'OK%':>7} {'Viol':>5}")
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
            print(f"{net:<4} {pol:<11} {med:>9.2f} {p95:>9.2f} {avg_b:>10.0f} {avg_f:>10.2f} {ok_pct:>6.2f}% {stats_violations[k]:>5}")
    print(f"\nSaved Phase C evaluation dataset to: {out_path}")


if __name__ == "__main__":
    main()
