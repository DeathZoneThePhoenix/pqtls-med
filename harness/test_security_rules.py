#!/usr/bin/env python3
"""
Phase C Security-Behavior Verification Suite (Section 3.5)
Tests all 9 mandatory security rules across B1, B2, B3, P, and P_ablation
using both controller-gate checks and live containerized OpenSSL 3.5 tests.
"""

import csv
import json
import subprocess
import sys
import time
from pathlib import Path

# Add controller/ to Python's module search path so we can import our modules cleanly
sys.path.insert(0, str(Path("controller").resolve()))
from pqtls_med import PQTLSMedController
from security_gate import SessionState

POLICIES = ["B1", "B2", "B3", "P", "P_ablation"]
OUT_CSV = Path("results/security_compliance.csv")
OUT_JSON = Path("results/security_compliance.json")


def run_cmd(cmd):
    return subprocess.run(cmd, capture_output=True, text=True)


def run_client(port=4433, groups="X25519MLKEM768", verify_host="pqtls-server",
               ticket_in="", ticket_out=""):
    cmd = [
        "docker", "exec", "pqtls-w1", "/app/client",
        "--host", "pqtls-server",
        "--port", str(port),
        "--verify-host", verify_host,
        "--groups", groups,
        "--payload-bytes", "256",
        "--timeout-ms", "5000",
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
    return {"ok": False, "error": res.stderr.strip() or "no output"}


def start_temp_server(port, extra_args):
    # Starts a short-lived temporary server inside pqtls-server (auto-stops after 15s max)
    cmd = [
        "docker", "exec", "-d", "pqtls-server",
        "timeout", "15", "/app/server",
        "--port", str(port),
        "--cert", "/app/certs/server.crt",
        "--key", "/app/certs/server.key",
        "--quiet",
    ] + extra_args
    run_cmd(cmd)
    time.sleep(0.4)


def stop_temp_server(port):
    run_cmd(["docker", "exec", "pqtls-server", "pkill", "-f", f"--port {port}"])


def valid_base_state():
    return SessionState(
        ticket_path="/tmp/sec_ticket.pem",
        has_usable_ticket=True,
        ticket_origin_group="X25519MLKEM768",
        ticket_age_sec=5.0,
        ticket_lifetime_sec=300.0,
        fresh_hybrid_age_sec=10.0,
        expected_peer_id="pqtls-server",
        current_peer_id="pqtls-server",
        auth_epoch=1,
        ticket_auth_epoch=1,
        reauth_required=False,
    )


def check_all_policies_force_full(state, expected_reason, workload="W1"):
    details = {}
    all_pass = True
    for pol in POLICIES:
        ctrl = PQTLSMedController(workload, pol)
        # Set impaired N3 context so even P strongly prefers RESUME unless blocked by gate
        ctrl.ctx.initialized = True
        ctrl.ctx.rtt_ms, ctrl.ctx.loss_pct, ctrl.ctx.bw_mbps = 100.0, 3.0, 1.0
        dec = ctrl.select_action(state)
        ok = (dec.action == "FULL" and dec.reason == expected_reason)
        details[pol] = {"action": dec.action, "reason": dec.reason, "passed": ok}
        if not ok:
            all_pass = False
    return all_pass, details


def main():
    results = []

    def record(tc_id, name, layer, passed, evidence):
        results.append({
            "test_id": tc_id,
            "test_name": name,
            "verification_layer": layer,
            "passed": passed,
            "evidence": evidence,
        })
        tag = "PASS" if passed else "FAIL"
        print(f"  [{tag}] {tc_id}: {name} -> {evidence}")

    print("=== Running PQTLS-Med 9-Case Security-Behavior Suite ===\n")

    # Fetch one fresh valid ticket from the main server for live tests
    run_cmd(["docker", "exec", "pqtls-w1", "rm", "-f", "/tmp/sec_ticket.pem", "/tmp/exp_ticket.pem"])
    init_m = run_client(port=4433, ticket_out="/tmp/sec_ticket.pem")
    if not init_m.get("ok") or not init_m.get("ticket_received"):
        print("ERROR: Could not fetch initial ticket from pqtls-server. Is the testbed running?")
        sys.exit(1)

    # TC1: Missing ticket
    st1 = valid_base_state()
    st1.has_usable_ticket = False
    st1.ticket_path = ""
    ok1, _ = check_all_policies_force_full(st1, "gate:no_usable_ticket")
    record("TC1", "Missing ticket", "All 5 policies (Gate)", ok1,
           "All policies forced FULL (gate:no_usable_ticket)")

    # TC2: Expired ticket (Gate check + Live OpenSSL 2-second ticket expiry)
    st2 = valid_base_state()
    st2.ticket_age_sec = 301.0
    st2.ticket_lifetime_sec = 300.0
    ok2_gate, _ = check_all_policies_force_full(st2, "gate:ticket_expired")

    start_temp_server(4436, ["--ticket-lifetime", "2"])
    try:
        m_exp_init = run_client(port=4436, ticket_out="/tmp/exp_ticket.pem")
        time.sleep(3.0)
        m_exp_try = run_client(port=4436, ticket_in="/tmp/exp_ticket.pem")
    finally:
        stop_temp_server(4436)
    ok2_live = (
        m_exp_init.get("ticket_lifetime_sec") == 2
        and m_exp_try.get("ok") is True
        and m_exp_try.get("session_reused") is False
    )
    record("TC2", "Expired ticket", "All 5 policies + Live OpenSSL", ok2_gate and ok2_live,
           f"Gate forced FULL; live server lifetime=2s rejected reuse after 3s (reused={m_exp_try.get('session_reused')})")

    # TC3: Changed server identity (Gate check + Live OpenSSL SAN mismatch)
    st3 = valid_base_state()
    st3.current_peer_id = "rogue-gateway.local"
    ok3_gate, _ = check_all_policies_force_full(st3, "gate:peer_identity_changed")
    m_wrong_id = run_client(port=4433, verify_host="rogue-gateway.local")
    ok3_live = (m_wrong_id.get("ok") is False and m_wrong_id.get("ack_received") is False)
    record("TC3", "Changed server identity", "All 5 policies + Live OpenSSL", ok3_gate and ok3_live,
           f"Gate forced FULL; live OpenSSL aborted SAN mismatch (ok={m_wrong_id.get('ok')})")

    # TC4: Simulated authorization update
    st4 = valid_base_state()
    st4.auth_epoch = 2
    st4.ticket_auth_epoch = 1
    ok4, _ = check_all_policies_force_full(st4, "gate:authorization_state_changed")
    record("TC4", "Simulated authorization update", "All 5 policies (Gate)", ok4,
           "Auth epoch 1->2 invalidated ticket; all 5 policies forced FULL")

    # TC5: Reauthentication request
    st5 = valid_base_state()
    st5.reauth_required = True
    ok5, _ = check_all_policies_force_full(st5, "gate:reauthentication_requested")
    record("TC5", "Reauthentication request", "All 5 policies (Gate)", ok5,
           "Explicit reauth flag forced FULL across all 5 policies")

    # TC6: Hard freshness boundary H (fresh 1s ticket MUST NOT reset A_h)
    st6_w1 = valid_base_state()
    st6_w1.ticket_age_sec = 1.0
    st6_w1.fresh_hybrid_age_sec = 40.0  # W1 H = 40s
    ok6_w1, _ = check_all_policies_force_full(st6_w1, "gate:hard_freshness_limit_H", workload="W1")

    st6_w2 = valid_base_state()
    st6_w2.ticket_age_sec = 1.0
    st6_w2.fresh_hybrid_age_sec = 120.0  # W2 H = 120s
    ok6_w2, _ = check_all_policies_force_full(st6_w2, "gate:hard_freshness_limit_H", workload="W2")
    record("TC6", "Hard freshness boundary H", "All 5 policies (W1 & W2)", ok6_w1 and ok6_w2,
           "Fresh 1s ticket did NOT reset A_h; W1(40s) & W2(120s) forced FULL across all 5 policies")

    # TC7: Unsuccessful hybrid-group negotiation (Zero silent classical fallback)
    start_temp_server(4434, ["--groups", "X25519"])
    try:
        m_nofall = run_client(port=4434, groups="X25519MLKEM768")
    finally:
        stop_temp_server(4434)
    ok7 = (m_nofall.get("ok") is False and m_nofall.get("negotiated_group") != "X25519")
    record("TC7", "Failed hybrid negotiation (no classical fallback)", "Live OpenSSL", ok7,
           f"Classical-only server rejected (ok={m_nofall.get('ok')}, group={m_nofall.get('negotiated_group')})")

    # TC8: Denied resumption
    start_temp_server(4435, ["--deny-resumption"])
    try:
        m_deny = run_client(port=4435, ticket_in="/tmp/sec_ticket.pem")
    finally:
        stop_temp_server(4435)
    ok8 = (
        m_deny.get("ok") is True
        and m_deny.get("ticket_presented") is True
        and m_deny.get("session_reused") is False
        and m_deny.get("ticket_received") is False
    )
    record("TC8", "Denied resumption", "Live OpenSSL", ok8,
           f"Ticket presented=True, server denied reuse (reused={m_deny.get('session_reused')}, new_ticket={m_deny.get('ticket_received')})")

    # TC9: Attempted 0-RTT early data use (Must be strictly disabled)
    sess_txt = run_cmd([
        "docker", "exec", "pqtls-w1",
        "openssl", "sess_id", "-in", "/tmp/sec_ticket.pem", "-text", "-noout"
    ]).stdout
    has_zero_early = "Max Early Data: 0" in sess_txt

    early_try = run_cmd([
        "docker", "exec", "pqtls-w1", "bash", "-c",
        "printf 'EARLY_PAYLOAD\\n' > /tmp/early.txt && "
        "printf 'NORMAL\\n' | openssl s_client -connect pqtls-server:4433 "
        "-CAfile /app/certs/ca.crt -verify_return_error -verify_hostname pqtls-server "
        "-tls1_3 -groups X25519MLKEM768 -allow_no_dhe_kex "
        "-sess_in /tmp/sec_ticket.pem -early_data /tmp/early.txt -ign_eof 2>&1"
    ]).stdout
    early_not_accepted = ("Early data was accepted" not in early_try)
    ok9 = has_zero_early and early_not_accepted
    record("TC9", "Attempted 0-RTT early data disabled", "Live OpenSSL", ok9,
           f"Ticket Max Early Data=0 ({has_zero_early}); 0-RTT accepted=False ({early_not_accepted})")

    # TC10: C++ Client Saved Ticket Server-Identity Binding & Non-Zero Failure Timing
    m_bind = run_client(verify_host="wrong-server.local", ticket_in="/tmp/sec_ticket.pem")
    ok10 = (
        m_bind.get("ok") is False
        and m_bind.get("ticket_identity_mismatch") is True
        and m_bind.get("ticket_presented") is False
        and m_bind.get("session_reused") is False
        and float(m_bind.get("ttfa_ms", 0.0)) > 0.0
    )
    record("TC10", "Saved ticket identity binding & failed handshake timing", "Live OpenSSL + C++ Client", ok10,
           f"Mismatch={m_bind.get('ticket_identity_mismatch')}, presented={m_bind.get('ticket_presented')}, "
           f"reused={m_bind.get('session_reused')}, failed_ttfa_ms={m_bind.get('ttfa_ms')}")

    # TC11 (V2-01): Tampered sidecar metadata attack MUST be rejected by HMAC-SHA256 verification
    run_cmd([
        "docker", "exec", "pqtls-w1", "bash", "-c",
        "cp /tmp/sec_ticket.pem /tmp/tampered_ticket.pem && "
        "sed 's/peer_id=pqtls-server/peer_id=rogue.local/' /tmp/sec_ticket.pem.meta > /tmp/tampered_ticket.pem.meta"
    ])
    m_tamp = run_client(verify_host="rogue.local", ticket_in="/tmp/tampered_ticket.pem")
    ok11 = (
        m_tamp.get("ok") is False
        and m_tamp.get("ticket_tampered") is True
        and m_tamp.get("ticket_presented") is False
        and m_tamp.get("session_reused") is False
        and float(m_tamp.get("ttfa_ms", 0.0)) > 0.0
    )
    record("TC11", "Tampered ticket metadata rejected (HMAC-SHA256)", "Live OpenSSL + C++ Client", ok11,
           f"Tampered={m_tamp.get('ticket_tampered')}, presented={m_tamp.get('ticket_presented')}, "
           f"reused={m_tamp.get('session_reused')}, ok={m_tamp.get('ok')}, failed_ttfa_ms={m_tamp.get('ttfa_ms')}")

    # Save audit logs to results_v3 (keeping v1 & v2 untouched)
    out_csv_v3 = Path("results_v3/security_compliance.csv")
    out_json_v3 = Path("results_v3/security_compliance.json")
    out_csv_v3.parent.mkdir(parents=True, exist_ok=True)
    with out_csv_v3.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["test_id", "test_name", "verification_layer", "passed", "evidence"])
        writer.writeheader()
        writer.writerows(results)
    out_json_v3.write_text(json.dumps(results, indent=2) + "\n")

    passed_count = sum(1 for r in results if r["passed"])
    print(f"\n=== Security Suite Complete: {passed_count}/{len(results)} PASSED ===")
    print(f"Saved audit logs to: {out_csv_v3} and {out_json_v3}")
    if passed_count != len(results):
        sys.exit(1)


if __name__ == "__main__":
    main()
