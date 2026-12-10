#!/usr/bin/env python3
"""
Phase A (O1 / RQ1) Benchmark Harness -> Deliverable D1
Measures Classical (X25519) vs Hybrid (X25519MLKEM768) across Full and
1-RTT PSK-only (psk_ke) Resumed sessions for W1/W2 and N1-N4.
"""

import argparse
import csv
import json
import random
import statistics
import subprocess
import sys
import time
from collections import defaultdict
from pathlib import Path

WORKLOADS = {
    "W1": {"container": "pqtls-w1", "payload_bytes": 256},
    "W2": {"container": "pqtls-w2", "payload_bytes": 1024},
}
# Matched static network conditions: Favorable (N1), Neutral/Moderate (N2), Unfavorable/Impaired (N3)
# Every (full, resume) pair is strictly evaluated under the IDENTICAL applied network condition.
NETWORKS = ["N1", "N2", "N3"]
GROUPS = ["X25519", "X25519MLKEM768"]
TICKET_PATH = "/tmp/phase_a_ticket.pem"

CSV_FIELDS = [
    "pair_id", "seed", "workload", "network", "net_applied",
    "origin_group", "attempt_mode", "timestamp_utc",
    "ok", "requested_groups", "negotiated_group", "cipher", "psk_mode",
    "payload_bytes", "ticket_presented", "ticket_identity_mismatch", "verify_host",
    "session_reused", "ticket_received", "ticket_lifetime_sec", "ack_received",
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


def run_client(container, group, payload_bytes, ticket_in="", ticket_out=""):
    cmd = [
        "docker", "exec", container, "/app/client",
        "--host", "pqtls-server",
        "--groups", group,
        "--payload-bytes", str(payload_bytes),
        "--timeout-ms", "10000",
    ]
    if ticket_in:
        cmd += ["--ticket-in", ticket_in]
    if ticket_out:
        cmd += ["--ticket-out", ticket_out]

    t_call0 = time.monotonic()
    res = run_cmd(cmd)
    call_elapsed_ms = round((time.monotonic() - t_call0) * 1000.0, 3)
    out = res.stdout.strip()
    if out:
        try:
            return json.loads(out.splitlines()[-1])
        except json.JSONDecodeError:
            pass
    return {
        "ok": False, "requested_groups": group, "negotiated_group": "none",
        "cipher": "none", "psk_mode": "psk_ke", "payload_bytes": payload_bytes,
        "ticket_presented": bool(ticket_in), "ticket_identity_mismatch": False,
        "verify_host": "pqtls-server", "session_reused": False,
        "ticket_received": False, "ticket_lifetime_sec": 0, "ack_received": False,
        "tcp_connect_ms": call_elapsed_ms, "tls_handshake_ms": 0.0, "app_exchange_ms": 0.0,
        "ttfa_ms": call_elapsed_ms, "tls_bytes_tx": 0, "tls_bytes_rx": 0, "tcp_retrans": 0,
        "tcp_rtt_us": 0, "cpu_user_ms": 0.0, "cpu_sys_ms": 0.0, "cpu_total_ms": 0.0,
        "peak_rss_kb": 0, "error": (res.stderr.strip() or "no client output"),
    }


def main():
    parser = argparse.ArgumentParser(description="Run PQTLS-Med Phase A benchmark (D1)")
    parser.add_argument("--seeds", type=int, default=20, help="Seeded pairs per cell (default: 20)")
    parser.add_argument("--out", default="results_v2/phase_a_baseline.csv", help="Output CSV path")
    args = parser.parse_args()

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    # Build deterministic list of all (workload, network, group, seed) pairs
    schedule = []
    for seed in range(1, args.seeds + 1):
        block = [
            (w, n, g, seed)
            for w in WORKLOADS
            for n in NETWORKS
            for g in GROUPS
        ]
        # Deterministic per-seed order to avoid systematic warm-up bias
        random.Random(1000 + seed).shuffle(block)
        schedule.extend(block)

    total_pairs = len(schedule)
    print(f"[Phase A] Starting {total_pairs} pairs ({total_pairs * 2} TLS connections) -> {out_path}")
    t0 = time.monotonic()

    summary = defaultdict(list)

    try:
        with out_path.open("w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=CSV_FIELDS, extrasaction="ignore")
            writer.writeheader()

            for pair_id, (workload, network, group, seed) in enumerate(schedule, start=1):
                cfg = WORKLOADS[workload]
                container = cfg["container"]
                payload = cfg["payload_bytes"]

                # Clean slate: remove any previous ticket & identity metadata inside this container
                run_cmd(["docker", "exec", container, "rm", "-f", TICKET_PATH, TICKET_PATH + ".meta"])

                # Matched design: BOTH full and resumed connections execute under IDENTICAL netem conditions
                net_full = network
                net_resume = network

                # 1) FULL handshake + capture NewSessionTicket
                set_netem(container, net_full)
                ts_full = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
                m_full = run_client(container, group, payload, ticket_out=TICKET_PATH)

                row_full = {
                    "pair_id": pair_id, "seed": seed, "workload": workload,
                    "network": network, "net_applied": net_full,
                    "origin_group": group, "attempt_mode": "full",
                    "timestamp_utc": ts_full, **m_full,
                }
                writer.writerow(row_full)

                # 2) RESUMED 1-RTT connection using the freshly saved ticket
                if net_resume != net_full:
                    set_netem(container, net_resume)
                ts_res = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
                m_res = run_client(container, group, payload, ticket_in=TICKET_PATH)

                row_res = {
                    "pair_id": pair_id, "seed": seed, "workload": workload,
                    "network": network, "net_applied": net_resume,
                    "origin_group": group, "attempt_mode": "resume",
                    "timestamp_utc": ts_res, **m_res,
                }
                writer.writerow(row_res)
                f.flush()

                # Collect quick summary stats for valid runs
                if m_full.get("ok"):
                    summary[(group, "full", net_full)].append(m_full)
                if m_res.get("ok") and m_res.get("session_reused"):
                    summary[(group, "resume", net_resume)].append(m_res)

                if pair_id % 10 == 0 or pair_id == total_pairs:
                    elapsed = time.monotonic() - t0
                    print(
                        f"  Progress: {pair_id}/{total_pairs} pairs "
                        f"({pair_id * 100 / total_pairs:.1f}%) | elapsed {elapsed:.1f}s",
                        flush=True,
                    )
    finally:
        # Always restore both containers to clean unimpaired links on exit
        for cfg in WORKLOADS.values():
            run_cmd(["bash", "harness/netem.sh", cfg["container"], "clear"])

    print("\n=== Phase A Quick Summary (Median TTFA, Handshake, Server->Client Bytes) ===")
    print(f"{'Group':<16} {'Mode':<8} {'Net':<5} {'N':>4} {'Med TTFA(ms)':>13} {'Med HS(ms)':>11} {'Med RX(B)':>10}")
    for key in sorted(summary.keys()):
        rows = summary[key]
        med_ttfa = statistics.median(r["ttfa_ms"] for r in rows)
        med_hs = statistics.median(r["tls_handshake_ms"] for r in rows)
        med_rx = statistics.median(r["tls_bytes_rx"] for r in rows)
        print(f"{key[0]:<16} {key[1]:<8} {key[2]:<5} {len(rows):>4} {med_ttfa:>13.2f} {med_hs:>11.2f} {med_rx:>10.0f}")
    print(f"\nSaved complete dataset to: {out_path}")


if __name__ == "__main__":
    main()
