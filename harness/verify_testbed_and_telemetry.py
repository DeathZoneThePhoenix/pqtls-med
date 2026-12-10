#!/usr/bin/env python3
"""
Docker, OpenSSL 3.5, X25519MLKEM768, Resumption, Cgroup Limits, tc/netem,
and Passive Telemetry Validation Suite -> results_v2/
"""

import json
import statistics
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path("controller").resolve()))
from pqtls_med import PassiveContextEstimator

OUT_DIR = Path("results_v3")


def run_cmd(cmd):
    return subprocess.run(cmd, capture_output=True, text=True)


def run_client(container, args):
    res = run_cmd(["docker", "exec", container, "/app/client"] + args)
    out = res.stdout.strip()
    if out:
        try:
            return json.loads(out.splitlines()[-1])
        except json.JSONDecodeError:
            pass
    return {"ok": False, "error": res.stderr.strip() or "no output"}


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    report_lines = ["=== PQTLS-Med Testbed & Environment Verification ===", ""]

    # 1. Docker containers & cgroup CPU/RAM limits
    report_lines.append("1. Docker Containers & Cgroup Limits:")
    ps = run_cmd(["docker", "ps", "--format", "table {{.Names}}\t{{.Image}}\t{{.Status}}"]).stdout.strip()
    report_lines.append(ps)
    for c in ("pqtls-server", "pqtls-w1", "pqtls-w2"):
        insp = run_cmd(["docker", "inspect", c, "--format", "NanoCpus={{.HostConfig.NanoCpus}} Memory={{.HostConfig.Memory}}"]).stdout.strip()
        cpu_max = run_cmd(["docker", "exec", c, "cat", "/sys/fs/cgroup/cpu.max"]).stdout.strip()
        mem_max = run_cmd(["docker", "exec", c, "cat", "/sys/fs/cgroup/memory.max"]).stdout.strip()
        report_lines.append(f"  {c}: {insp} | cgroup cpu.max={cpu_max} | cgroup memory.max={mem_max}")

    # 2. OpenSSL version
    ov = run_cmd(["docker", "exec", "pqtls-server", "openssl", "version"]).stdout.strip()
    report_lines.append(f"\n2. OpenSSL Version: {ov}")

    # 3. Live X25519MLKEM768 Full + 1-RTT Resumption Verification
    run_cmd(["docker", "exec", "pqtls-w1", "rm", "-f", "/tmp/ver_t.pem", "/tmp/ver_t.pem.meta"])
    run_cmd(["bash", "harness/netem.sh", "pqtls-w1", "clear"])
    m_full = run_client("pqtls-w1", ["--host", "pqtls-server", "--groups", "X25519MLKEM768", "--payload-bytes", "256", "--ticket-out", "/tmp/ver_t.pem"])
    m_res = run_client("pqtls-w1", ["--host", "pqtls-server", "--groups", "X25519MLKEM768", "--payload-bytes", "256", "--ticket-in", "/tmp/ver_t.pem", "--ticket-out", "/tmp/ver_t.pem"])
    m_mis = run_client("pqtls-w1", ["--host", "pqtls-server", "--verify-host", "rogue.local", "--groups", "X25519MLKEM768", "--payload-bytes", "256", "--ticket-in", "/tmp/ver_t.pem"])

    hs_log = {"full_hybrid": m_full, "resumed_1rtt": m_res, "identity_mismatch_rejected": m_mis}
    (OUT_DIR / "handshake_verification_log.json").write_text(json.dumps(hs_log, indent=2) + "\n")
    report_lines.append("\n3. Handshake & Resumption Verification:")
    report_lines.append(f"  Full Hybrid: ok={m_full.get('ok')} group={m_full.get('negotiated_group')} reused={m_full.get('session_reused')} tx+rx={m_full.get('tls_bytes_tx',0)+m_full.get('tls_bytes_rx',0)}B ttfa={m_full.get('ttfa_ms')}ms")
    report_lines.append(f"  1-RTT Resume: ok={m_res.get('ok')} group={m_res.get('negotiated_group')} reused={m_res.get('session_reused')} tx+rx={m_res.get('tls_bytes_tx',0)+m_res.get('tls_bytes_rx',0)}B ttfa={m_res.get('ttfa_ms')}ms")
    report_lines.append(f"  Identity Mismatch: ok={m_mis.get('ok')} mismatch={m_mis.get('ticket_identity_mismatch')} presented={m_mis.get('ticket_presented')} failed_ttfa={m_mis.get('ttfa_ms')}ms")

    # 4. tc/netem & Passive Telemetry Validation across N1, N2, N3
    report_lines.append("\n4. tc/netem Qdisc & PassiveContextEstimator Validation:")
    tel_results = []
    scenarios = [
        ("N1", 5.0, 0.0, 20.0),
        ("N2", 50.0, 1.0, 5.0),
        ("N3", 100.0, 3.0, 1.0),
    ]
    try:
        for name, cfg_rtt, cfg_loss, cfg_bw in scenarios:
            run_cmd(["bash", "harness/netem.sh", "pqtls-w1", name])
            qdisc = run_cmd(["docker", "exec", "pqtls-w1", "tc", "qdisc", "show", "dev", "eth0"]).stdout.strip()
            report_lines.append(f"  [{name}] tc qdisc: {qdisc}")

            est = PassiveContextEstimator(alpha=0.7)
            rtts, losses, bws, raw_rtts, retrans_tot = [], [], [], [], 0
            n_probes = 30
            for _ in range(n_probes):
                m = run_client("pqtls-w1", ["--host", "pqtls-server", "--groups", "X25519MLKEM768", "--payload-bytes", "256"])
                est.update(m)
                rtts.append(est.rtt_ms)
                losses.append(est.loss_pct)
                bws.append(est.bw_mbps)
                if m.get("tcp_rtt_us", 0) > 0:
                    raw_rtts.append(m["tcp_rtt_us"] / 1000.0)
                retrans_tot += int(m.get("tcp_retrans", 0))

            row = {
                "scenario": name,
                "n_probes": n_probes,
                "cfg_rtt_ms": cfg_rtt, "obs_rtt_ms_mean": round(statistics.mean(rtts), 2),
                "raw_tcp_rtt_ms_mean": round(statistics.mean(raw_rtts), 2) if raw_rtts else 0.0,
                "cfg_loss_pct": cfg_loss, "obs_loss_pct_mean": round(statistics.mean(losses), 2),
                "total_tcp_retrans": retrans_tot,
                "cfg_bw_mbps": cfg_bw, "obs_bw_mbps_mean": round(statistics.mean(bws), 2),
                "tc_qdisc": qdisc,
            }
            tel_results.append(row)
            report_lines.append(
                f"    Configured=({cfg_rtt}ms, {cfg_loss}%, {cfg_bw}Mbps) | "
                f"Observed EWMA ({n_probes} probes)=({row['obs_rtt_ms_mean']}ms, {row['obs_loss_pct_mean']}%, {row['obs_bw_mbps_mean']}Mbps) | "
                f"Retrans={retrans_tot}"
            )
    finally:
        run_cmd(["bash", "harness/netem.sh", "pqtls-w1", "clear"])

    (OUT_DIR / "telemetry_validation.json").write_text(json.dumps(tel_results, indent=2) + "\n")
    (OUT_DIR / "testbed_verification.txt").write_text("\n".join(report_lines) + "\n")
    print("\n".join(report_lines))


if __name__ == "__main__":
    main()
