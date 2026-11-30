#!/usr/bin/env python3
"""
RQ3 / Phase C Comparative Evaluation & Sequence-Block Bootstrap Analysis (Deliverable D3)
Zero external dependencies — runs identically on Windows and Linux.
"""

import argparse
import csv
import math
import random
import statistics
from collections import defaultdict
from pathlib import Path

OUT_DIR = Path("analysis/outputs")
NETWORKS = ["N1", "N2", "N3", "N4"]
POLICIES = ["B1", "B2", "B3", "P", "P_ablation"]


def percentile(vals, p):
    if not vals:
        return 0.0
    s = sorted(vals)
    k = (len(s) - 1) * (p / 100.0)
    lo, hi = math.floor(k), math.ceil(k)
    if lo == hi:
        return s[int(k)]
    return s[lo] + (s[hi] - s[lo]) * (k - lo)


def seq_block_bootstrap_p95(seq_map, n_boot=2000, seed=42):
    """
    Sequence-block bootstrap (Proposal Section 3.6):
    Resamples independent seeded sequences (not individual connections within a sequence).
    """
    seq_ids = list(seq_map.keys())
    if not seq_ids:
        return (0.0, 0.0)
    rng = random.Random(seed)
    n = len(seq_ids)
    boots = []
    for _ in range(n_boot):
        pooled = []
        for _ in range(n):
            pooled.extend(seq_map[seq_ids[rng.randrange(n)]])
        if pooled:
            boots.append(percentile(pooled, 95))
    return (percentile(boots, 2.5), percentile(boots, 97.5)) if boots else (0.0, 0.0)


def write_policy_svg(out_path, title, ylabel, networks, policies, matrix, colors):
    w, h = 900, 450
    ml, mr, mt, mb = 78, 30, 62, 85
    pw, ph = w - ml - mr, h - mt - mb
    max_val = max((v for row in matrix for v in row), default=1.0) * 1.15

    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
        '<style>text{font-family:Segoe UI,Arial,sans-serif;fill:#1f2937;}</style>',
        f'<rect width="{w}" height="{h}" fill="#ffffff"/>',
        f'<text x="{w/2}" y="28" text-anchor="middle" font-size="16" font-weight="bold">{title}</text>',
        f'<text x="20" y="{mt + ph/2}" text-anchor="middle" font-size="12" transform="rotate(-90 20 {mt + ph/2})">{ylabel}</text>',
    ]
    for i in range(6):
        val = max_val * i / 5.0
        y = mt + ph - (val / max_val) * ph
        lines.append(f'<line x1="{ml}" y1="{y:.1f}" x2="{ml+pw}" y2="{y:.1f}" stroke="#e5e7eb" stroke-width="1"/>')
        lines.append(f'<text x="{ml-8}" y="{y+4:.1f}" text-anchor="end" font-size="11">{val:.1f}</text>')

    lines.append(f'<line x1="{ml}" y1="{mt}" x2="{ml}" y2="{mt+ph}" stroke="#374151" stroke-width="1.5"/>')
    lines.append(f'<line x1="{ml}" y1="{mt+ph}" x2="{ml+pw}" y2="{mt+ph}" stroke="#374151" stroke-width="1.5"/>')

    gw = pw / len(networks)
    bw = (gw * 0.80) / len(policies)
    pad = gw * 0.10
    for gi, net in enumerate(networks):
        gx = ml + gi * gw + pad
        for si, pol in enumerate(policies):
            val = matrix[gi][si]
            bh = (val / max_val) * ph
            bx = gx + si * bw
            by = mt + ph - bh
            lines.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bw-2:.1f}" height="{bh:.1f}" fill="{colors[si]}" rx="2"/>')
            if bh > 14:
                lines.append(f'<text x="{bx+(bw-2)/2:.1f}" y="{by-4:.1f}" text-anchor="middle" font-size="9">{val:.1f}</text>')
        lines.append(f'<text x="{ml+gi*gw+gw/2:.1f}" y="{mt+ph+20}" text-anchor="middle" font-size="12" font-weight="600">{net}</text>')

    lx, ly = ml + 20, h - 22
    for si, pol in enumerate(policies):
        lines.append(f'<rect x="{lx}" y="{ly-10}" width="12" height="12" fill="{colors[si]}" rx="2"/>')
        lines.append(f'<text x="{lx+17}" y="{ly}" font-size="11.5">{pol}</text>')
        lx += len(pol) * 7.5 + 48

    lines.append("</svg>")
    out_path.write_text("\n".join(lines), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description="Analyze Phase C comparative evaluation dataset (D3)")
    parser.add_argument("--input", default="results/phase_c_eval.csv")
    args = parser.parse_args()

    in_path = Path(args.input)
    if not in_path.exists():
        print(f"[Phase C Analysis] Input not found: {in_path} (run harness/run_phase_c.py in VM first)")
        return

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    rows = list(csv.DictReader(in_path.open(newline="", encoding="utf-8")))

    # Group by (network, policy) and track per-sequence aggregates
    seq_ttfa = defaultdict(lambda: defaultdict(list))
    seq_bytes = defaultdict(lambda: defaultdict(int))
    seq_cpu = defaultdict(lambda: defaultdict(float))
    seq_fresh = defaultdict(lambda: defaultdict(int))
    ok_counts = defaultdict(lambda: [0, 0])
    viol_counts = defaultdict(int)
    dec_times = defaultdict(list)

    for r in rows:
        net, pol = r["network"], r["policy"]
        sid = r["seq_id"]
        step = int(r["step"])
        ok = r["ok"].strip().lower() == "true"
        reused = r["session_reused"].strip().lower() == "true"
        viol = r["policy_violation"].strip().lower() == "true"

        seq_bytes[(net, pol)][sid] += int(r["tls_bytes_tx"]) + int(r["tls_bytes_rx"])
        seq_cpu[(net, pol)][sid] += float(r["cpu_total_ms"])
        if ok and not reused and r["negotiated_group"] == "X25519MLKEM768":
            seq_fresh[(net, pol)][sid] += 1

        if step > 0:
            ok_counts[(net, pol)][1] += 1
            if ok:
                ok_counts[(net, pol)][0] += 1
                seq_ttfa[(net, pol)][sid].append(float(r["total_ttfa_ms"]))
            if viol:
                viol_counts[(net, pol)] += 1
            dec_times[(net, pol)].append(float(r["decision_time_ms"]))

    summary = []
    for net in NETWORKS:
        for pol in POLICIES:
            k = (net, pol)
            all_t = [v for vals in seq_ttfa[k].values() for v in vals]
            p95 = percentile(all_t, 95)
            ci_lo, ci_hi = seq_block_bootstrap_p95(seq_ttfa[k])
            med = statistics.median(all_t) if all_t else 0.0
            avg_b = statistics.mean(seq_bytes[k].values()) if seq_bytes[k] else 0.0
            avg_cpu = statistics.mean(seq_cpu[k].values()) if seq_cpu[k] else 0.0
            avg_f = statistics.mean(seq_fresh[k].values()) if seq_fresh[k] else 0.0
            ok_c, tot_c = ok_counts[k]
            ok_pct = (100.0 * ok_c / tot_c) if tot_c else 0.0
            avg_dt = statistics.mean(dec_times[k]) if dec_times[k] else 0.0
            summary.append({
                "network": net, "policy": pol,
                "med_ttfa_ms": round(med, 2),
                "p95_ttfa_ms": round(p95, 2),
                "p95_ci95_lo": round(ci_lo, 2),
                "p95_ci95_hi": round(ci_hi, 2),
                "mean_seq_bytes": round(avg_b, 0),
                "mean_seq_cpu_ms": round(avg_cpu, 2),
                "mean_fresh_hybrids_per_seq": round(avg_f, 2),
                "mean_decision_ms": round(avg_dt, 4),
                "ok_pct": round(ok_pct, 2),
                "policy_violations": viol_counts[k],
            })

    out_csv = OUT_DIR / "phase_c_summary.csv"
    with out_csv.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(summary[0].keys()))
        writer.writeheader()
        writer.writerows(summary)

    md = [
        "# Phase C (O3 / RQ3) Comparative Evaluation Report — Deliverable D3",
        "",
        f"Source dataset: `{in_path}` (**{len(rows)}** total TLS connections; reconnect steps 1..10 analyzed with sequence-block bootstrap 95% CIs).",
        "",
        "| Network | Policy | Med TTFA (ms) | p95 TTFA (ms) | p95 95% Block-Bootstrap CI | Seq Bytes | Seq CPU (ms) | Fresh Hybrids/Seq | Decision (ms) | OK % | Violations |",
        "| :--- | :--- | ---: | ---: | :--- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for s in summary:
        md.append(
            f"| {s['network']} | **{s['policy']}** | {s['med_ttfa_ms']:.2f} | {s['p95_ttfa_ms']:.2f} | "
            f"[{s['p95_ci95_lo']:.2f}, {s['p95_ci95_hi']:.2f}] | {s['mean_seq_bytes']:.0f} | "
            f"{s['mean_seq_cpu_ms']:.1f} | {s['mean_fresh_hybrids_per_seq']:.2f} | "
            f"{s['mean_decision_ms']:.4f} | {s['ok_pct']:.2f}% | {s['policy_violations']} |"
        )
    (OUT_DIR / "phase_c_report.md").write_text("\n".join(md) + "\n", encoding="utf-8")

    lookup = {(s["network"], s["policy"]): s for s in summary}
    colors = ["#ef4444", "#f59e0b", "#64748b", "#10b981", "#6366f1"]
    mat_p95 = [[lookup[(n, p)]["p95_ttfa_ms"] for p in POLICIES] for n in NETWORKS]
    write_policy_svg(
        OUT_DIR / "fig_rq3_p95_ttfa.svg",
        "RQ3: p95 Time-to-First-Ack (TTFA) Across Hybrid Session Policies",
        "p95 TTFA (ms)", NETWORKS, POLICIES, mat_p95, colors,
    )

    print(f"[Phase C Analysis] Wrote {out_csv}, phase_c_report.md, and fig_rq3_p95_ttfa.svg in {OUT_DIR}")


if __name__ == "__main__":
    main()
