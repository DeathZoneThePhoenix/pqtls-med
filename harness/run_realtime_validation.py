#!/usr/bin/env python3
"""
Genuine Real-Time Monotonic Clock Integration Test (V2-02)
Runs real wall-clock paced connections (time.sleep + time.monotonic) with proportional
real-time thresholds (gap=1.0s, S=4.0s, H=8.0s, OpenSSL server --ticket-lifetime 6s)
so policy age A_h, ticket age A_t, and real OpenSSL server ticket expiry are verified 1-to-1.
"""

import csv
import json
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path("controller").resolve()))
from pqtls_med import PQTLSMedController
from security_gate import SessionState

OUT_CSV = Path("results_v3/realtime_clock_validation.csv")
TICKET_PATH = "/tmp/rt_clock_ticket.pem"


def run_cmd(cmd):
    return subprocess.run(cmd, capture_output=True, text=True)


def run_client(use_ticket):
    cmd = [
        "docker", "exec", "pqtls-w1", "/app/client",
        "--host", "pqtls-server", "--port", "4436",
        "--groups", "X25519MLKEM768", "--payload-bytes", "256",
        "--timeout-ms", "10000", "--ticket-out", TICKET_PATH,
    ]
    if use_ticket:
        cmd += ["--ticket-in", TICKET_PATH]
    res = run_cmd(cmd)
    out = res.stdout.strip()
    return json.loads(out.splitlines()[-1]) if out else {"ok": False, "error": res.stderr.strip()}


def main():
    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    run_cmd(["docker", "exec", "pqtls-w1", "rm", "-f", TICKET_PATH, TICKET_PATH + ".meta"])
    run_cmd(["bash", "harness/netem.sh", "pqtls-w1", "N1"])

    # Start temporary server with real 6-second OpenSSL ticket lifetime on port 4436
    run_cmd(["docker", "exec", "-d", "pqtls-server", "/app/server", "--port", "4436", "--ticket-lifetime", "6", "--quiet"])
    time.sleep(0.5)

    rows = []
    try:
        ctrl = PQTLSMedController("W1", "P")
        ctrl.soft_s = 4.0
        ctrl.hard_h = 8.0
        state = SessionState(ticket_path=TICKET_PATH, has_usable_ticket=False)

        t_seq0 = time.monotonic()
        t_last_full = t_seq0
        t_last_ticket = t_seq0

        for step in range(11):
            if step > 0:
                time.sleep(1.0)  # Genuine real-time wall-clock pacing!

            now = time.monotonic()
            wall_elapsed = now - t_seq0
            state.fresh_hybrid_age_sec = now - t_last_full
            state.ticket_age_sec = (now - t_last_ticket) if state.has_usable_ticket else 0.0

            dec = ctrl.select_action(state)
            m = run_client(use_ticket=(dec.action == "RESUME"))
            ctrl.ctx.update(m)

            t_after = time.monotonic()
            if m.get("ok") and m.get("negotiated_group") == "X25519MLKEM768":
                if not m.get("session_reused"):
                    t_last_full = t_after
                if m.get("ticket_received"):
                    state.has_usable_ticket = True
                    state.ticket_origin_group = "X25519MLKEM768"
                    state.ticket_peer_id = "pqtls-server"
                    t_last_ticket = t_after
                    state.ticket_lifetime_sec = float(m.get("ticket_lifetime_sec", 6.0))

            rows.append({
                "step": step,
                "wall_elapsed_sec": round(wall_elapsed, 3),
                "real_ah_before_sec": round(state.fresh_hybrid_age_sec, 3),
                "real_at_before_sec": round(state.ticket_age_sec, 3),
                "action_chosen": dec.action,
                "decision_reason": dec.reason,
                "ok": m.get("ok"),
                "session_reused": m.get("session_reused"),
                "ticket_received": m.get("ticket_received"),
                "ticket_saved": m.get("ticket_saved"),
                "ticket_lifetime_sec": m.get("ticket_lifetime_sec"),
                "ttfa_ms": m.get("ttfa_ms"),
            })
            print(f"  [RT step {step:2d}] wall={wall_elapsed:5.2f}s | A_h={state.fresh_hybrid_age_sec:4.2f}s | A_t={state.ticket_age_sec:4.2f}s | {dec.action:<6} ({dec.reason}) | reused={m.get('session_reused')}")

        total_wall = time.monotonic() - t_seq0
        print(f"\n[Real-Time Clock Validation] Total real wall-clock span: {total_wall:.2f}s (expected >= 10.0s)")
    finally:
        run_cmd(["docker", "exec", "pqtls-server", "pkill", "-f", "--port 4436"])
        run_cmd(["bash", "harness/netem.sh", "pqtls-w1", "clear"])

    with OUT_CSV.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    print(f"Saved real-time clock validation to: {OUT_CSV}")


if __name__ == "__main__":
    main()
