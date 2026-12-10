#!/usr/bin/env python3
"""
Phase B (O2 / RQ2) One-Factor Sensitivity & Cost-Model Pilot Harness
Runs 10-seed-per-level One-Factor-At-a-Time (OFAT) hybrid TLS checks plus
a 10-seed pilot calibration grid for fitting T_full and T_resume.
"""

import argparse
import csv
import json
import statistics
import subprocess
import time
from collections import defaultdict
from pathlib import Path

TICKET_PATH = "/tmp/phase_b_ticket.pem"

OFAT_LEVELS = [
    ("rtt",       "5ms",      "pqtls-w1", 256,   5, 0.0, 20,  0.0),
    ("rtt",       "100ms",    "pqtls-w1", 256, 100, 0.0, 20,  0.0),
    ("loss",      "0pct",     "pqtls-w1", 256,   5, 0.0, 20,  0.0),
    ("loss",      "3pct",     "pqtls-w1", 256,   5, 3.0, 20,  0.0),
    ("bandwidth", "20mbps",   "pqtls-w1", 256,   5, 0.0, 20,  0.0),
    ("bandwidth", "1mbps",    "pqtls-w1", 256,   5, 0.0,  1,  0.0),
    ("cpu_quota", "0.5_cpu",  "pqtls-w1", 256,   5, 0.0, 20,  0.0),
    ("cpu_quota", "1.0_cpu",  "pqtls-w2", 256,   5, 0.0, 20,  0.0),
    ("interval",  "5s",       "pqtls-w1", 256,   5, 0.0, 20,  5.0),
    ("interval",  "15s",      "pqtls-w1", 256,   5, 0.0, 20, 15.0),
]

PILOT_GRID = [
    ("grid_W1", "N1", "pqtls-w1",  256,   5, 0.0, 20, 0.0),
    ("grid_W1", "N2", "pqtls-w1",  256,  50, 1.0,  5, 0.0),
    ("grid_W1", "N3", "pqtls-w1",  256, 100, 3.0,  1, 0.0),
    ("grid_W2", "N1", "pqtls-w2", 1024,   5, 0.0, 20, 0.0),
    ("grid_W2", "N2", "pqtls-w2", 1024,  50, 1.0,  5, 0.0),
    ("grid_W2", "N3", "pqtls-w2", 1024, 100, 3.0,  1, 0.0),
]

CSV_FIELDS = [
    "run_id", "study_part", "factor", "level", "seed",
    "container", "workload", "payload_bytes",
    "rtt_cfg_ms", "loss_cfg_pct", "bw_cfg_mbps", "gap_cfg_sec",
    "attempt_mode", "timestamp_utc",
    "ok", "requested_groups", "negotiated_group", "cipher", "psk_mode",
    "ticket_presented", "ticket_identity_mismatch", "verify_host",
    "session_reused", "ticket_received",
    "ticket_lifetime_sec", "ack_received",
    "tcp_connect_ms", "tls_handshake_ms", "app_exchange_ms", "ttfa_ms",
    "tls_bytes_tx", "tls_bytes_rx", "tcp_retrans", "tcp_rtt_us",
    "cpu_user_ms", "cpu_sys_ms", "cpu_total_ms", "peak_rss_kb", "error",
]


def run_cmd(cmd):
    return subprocess.run(cmd, capture_output=True, text=True)


def set_custom_netem(container, rtt_ms, loss_pct, bw_mbps):
    res = run_cmd([
        "bash", "harness/netem.sh", container, "custom",
        str(rtt_ms), str(loss_pct), str(bw_mbps),
    ])
    if res.returncode != 0:
        raise RuntimeError(f"netem failed: {res.stderr.strip()}")


def run_hybrid_client(container, payload_bytes, ticket_in="", ticket_out=""):
    cmd = [
        "docker", "exec", container, "/app/client",
        "--host", "pqtls-server",
        "--groups", "X25519MLKEM768",
        "--payload-bytes", str(payload_bytes),
        "--timeout-ms", "10000",
    ]
    if ticket_in:
        cmd += ["--ticket-in", ticket_in]
    if ticket_out:
        cmd += ["--ticket-out", ticket_out]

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
        "ticket_presented": bool(ticket_in), "session_reused": False,
        "ticket_received": False, "ticket_lifetime_sec": 0, "ack_received": False,
        "tcp_connect_ms": 0.0, "tls_handshake_ms": 0.0, "app_exchange_ms": 0.0,
        "ttfa_ms": 0.0, "tls_bytes_tx": 0, "tls_bytes_rx": 0, "tcp_retrans": 0,
        "tcp_rtt_us": 0, "cpu_user_ms": 0.0, "cpu_sys_ms": 0.0, "cpu_total_ms": 0.0,
        "peak_rss_kb": 0, "error": (res.stderr.strip() or "no client output"),
    }


def main():
    parser = argparse.ArgumentParser(description="Run PQTLS-Med Phase B OFAT & Pilot Grid")
    parser.add_argument("--seeds", type=int, default=10, help="Seeds per level (default: 10)")
    parser.add_argument("--out", default="results/phase_b_pilot.csv", help="Output CSV path")
    args = parser.parse_args()

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    tasks = []
    for cfg in OFAT_LEVELS:
        tasks.append(("ofat", *cfg))
    for cfg in PILOT_GRID:
        tasks.append(("pilot_grid", *cfg))

    total_pairs = len(tasks) * args.seeds
    print(f"[Phase B] Running {total_pairs} hybrid pairs ({len(tasks)} configs x {args.seeds} seeds) -> {out_path}")
    t0 = time.monotonic()

    ofat_stats = defaultdict(lambda: {"full": [], "resume": []})
    run_id = 0

    try:
        with out_path.open("w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=CSV_FIELDS, extrasaction="ignore")
            writer.writeheader()

            for (study_part, factor, level, container, payload, rtt, loss, bw, gap) in tasks:
                workload = "W1" if container == "pqtls-w1" else "W2"
                set_custom_netem(container, rtt, loss, bw)
                print(
                    f"  -> [{study_part}] {factor}={level} ({workload}, {rtt}ms, {loss}%, {bw}Mbps, gap={gap}s)",
                    flush=True,
                )

                for seed in range(1, args.seeds + 1):
                    run_id += 1
                    run_cmd(["docker", "exec", container, "rm", "-f", TICKET_PATH])

                    ts_full = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
                    m_full = run_hybrid_client(container, payload, ticket_out=TICKET_PATH)
                    m_full.pop("payload_bytes", None)
                    writer.writerow({
                        "run_id": run_id, "study_part": study_part, "factor": factor,
                        "level": level, "seed": seed, "container": container,
                        "workload": workload, "payload_bytes": payload,
                        "rtt_cfg_ms": rtt, "loss_cfg_pct": loss,
                        "bw_cfg_mbps": bw, "gap_cfg_sec": gap,
                        "attempt_mode": "full", "timestamp_utc": ts_full, **m_full,
                    })

                    if gap > 0:
                        time.sleep(gap)

                    ts_res = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
                    m_res = run_hybrid_client(container, payload, ticket_in=TICKET_PATH)
                    m_res.pop("payload_bytes", None)
                    writer.writerow({
                        "run_id": run_id, "study_part": study_part, "factor": factor,
                        "level": level, "seed": seed, "container": container,
                        "workload": workload, "payload_bytes": payload,
                        "rtt_cfg_ms": rtt, "loss_cfg_pct": loss,
                        "bw_cfg_mbps": bw, "gap_cfg_sec": gap,
                        "attempt_mode": "resume", "timestamp_utc": ts_res, **m_res,
                    })
                    f.flush()

                    if m_full.get("ok"):
                        ofat_stats[(study_part, factor, level)]["full"].append(m_full)
                    if m_res.get("ok") and m_res.get("session_reused"):
                        ofat_stats[(study_part, factor, level)]["resume"].append(m_res)
    finally:
        for c in ("pqtls-w1", "pqtls-w2"):
            run_cmd(["bash", "harness/netem.sh", c, "clear"])

    elapsed = time.monotonic() - t0
    print(f"\n[Phase B] Finished in {elapsed:.1f}s. Quick Summary (Hybrid Full vs Resumed):")
    print(f"{'Part':<11} {'Factor':<10} {'Level':<9} {'Full TTFA':>10} {'Res TTFA':>10} {'Full HS':>9} {'Res HS':>9} {'Delta HS':>9}")
    for key in ofat_stats:
        full_rows = ofat_stats[key]["full"]
        res_rows = ofat_stats[key]["resume"]
        if not full_rows or not res_rows:
            continue
        f_ttfa = statistics.median(r["ttfa_ms"] for r in full_rows)
        r_ttfa = statistics.median(r["ttfa_ms"] for r in res_rows)
        f_hs = statistics.median(r["tls_handshake_ms"] for r in full_rows)
        r_hs = statistics.median(r["tls_handshake_ms"] for r in res_rows)
        print(
            f"{key[0]:<11} {key[1]:<10} {key[2]:<9} "
            f"{f_ttfa:>10.2f} {r_ttfa:>10.2f} {f_hs:>9.2f} {r_hs:>9.2f} {(f_hs - r_hs):>+9.2f}"
        )
    print(f"\nSaved Phase B pilot dataset to: {out_path}")


if __name__ == "__main__":
    main()
