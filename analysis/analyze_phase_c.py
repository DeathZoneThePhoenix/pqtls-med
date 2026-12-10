#!/usr/bin/env python3
"""
RQ3 / Phase C v2 Objective Comparative Evaluation & Sequence-Block Bootstrap Analysis (Deliverable D3)
Reports latency (Med/p95 + 95% block-bootstrap CI), bytes, CPU, Peak RSS, reliability/retries,
fresh-hybrid frequency, controller overhead, policy violations, AND N4 impaired-window (steps 7..11) analysis.
"""

import argparse
import csv
import math
import random
import statistics
from collections import defaultdict
from pathlib import Path

OUT_DIR = Path("analysis/outputs_v3")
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


def paired_seed_block_bootstrap_p95_diff(seed_map_a, seed_map_b, n_boot=2000, seed=42):
    """
    V2-07: Paired seed-block bootstrap 95% CI for p95(A) - p95(B).
    Resamples shared (workload, seed) block keys jointly for both policies.
    """
    keys = sorted(set(seed_map_a.keys()) & set(seed_map_b.keys()))
    if not keys:
        return (0.0, 0.0, 0.0)
    obs_a = [v for k in keys for v in seed_map_a[k]]
    obs_b = [v for k in keys for v in seed_map_b[k]]
    obs_diff = percentile(obs_a, 95) - percentile(obs_b, 95)
    rng = random.Random(seed)
    n = len(keys)
    diffs = []
    for _ in range(n_boot):
        pa, pb = [], []
        for _ in range(n):
            k = keys[rng.randrange(n)]
            pa.extend(seed_map_a[k])
            pb.extend(seed_map_b[k])
        if pa and pb:
            diffs.append(percentile(pa, 95) - percentile(pb, 95))
    return (obs_diff, percentile(diffs, 2.5), percentile(diffs, 97.5)) if diffs else (obs_diff, 0.0, 0.0)


def write_policy_svg(out_path, title, ylabel, networks, policies, matrix, colors):
    w, h = 920, 460
    ml, mr, mt, mb = 80, 30, 62, 85
    pw, ph = w - ml - mr, h - mt - mb
    max_val = max((v for row in matrix for v in row), default=1.0) * 1.16

    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
        '<style>text{font-family:Segoe UI,Arial,sans-serif;fill:#1f2937;}</style>',
        f'<rect width="{w}" height="{h}" fill="#ffffff"/>',
        f'<text x="{w/2}" y="28" text-anchor="middle" font-size="15.5" font-weight="bold">{title}</text>',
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
                lines.append(f'<text x="{bx+(bw-2)/2:.1f}" y="{by-4:.1f}" text-anchor="middle" font-size="8.8">{val:.1f}</text>')
        lines.append(f'<text x="{ml+gi*gw+gw/2:.1f}" y="{mt+ph+20}" text-anchor="middle" font-size="12" font-weight="600">{net}</text>')

    lx, ly = ml + 20, h - 22
    for si, pol in enumerate(policies):
        lines.append(f'<rect x="{lx}" y="{ly-10}" width="12" height="12" fill="{colors[si]}" rx="2"/>')
        lines.append(f'<text x="{lx+17}" y="{ly}" font-size="11.5">{pol}</text>')
        lx += len(pol) * 7.5 + 48

    lines.append("</svg>")
    out_path.write_text("\n".join(lines), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description="Analyze Phase C v3 comparative evaluation dataset (D3)")
    parser.add_argument("--input", default="results_v3/phase_c_eval.csv")
    args = parser.parse_args()

    in_path = Path(args.input)
    if not in_path.exists():
        print(f"[Phase C v2 Analysis] Input not found: {in_path}")
        return

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    rows = list(csv.DictReader(in_path.open(newline="", encoding="utf-8")))

    seq_ttfa = defaultdict(lambda: defaultdict(list))
    seq_bytes = defaultdict(lambda: defaultdict(int))
    seq_cpu = defaultdict(lambda: defaultdict(float))
    seq_rss = defaultdict(lambda: defaultdict(int))
    seq_fresh = defaultdict(lambda: defaultdict(int))
    ok_counts = defaultdict(lambda: [0, 0])
    first_ok_counts = defaultdict(lambda: [0, 0])
    ah_vals = defaultdict(list)
    retry_counts = defaultdict(int)
    failed_att_counts = defaultdict(int)
    viol_counts = defaultdict(int)
    dec_times = defaultdict(list)

    # Paired (workload, seed) maps for V2-07 paired difference bootstrap CIs
    paired_ttfa = defaultdict(lambda: defaultdict(list))
    paired_ttfa_by_w = defaultdict(lambda: defaultdict(list))
    paired_n4_imp = defaultdict(lambda: defaultdict(list))

    # N4 impaired-window (steps 7..11) focused tracking
    n4_imp_ttfa = defaultdict(lambda: defaultdict(list))
    n4_imp_fresh = defaultdict(lambda: defaultdict(int))

    for r in rows:
        net, pol = r["network"], r["policy"]
        wld, sd = r["workload"], r["seed"]
        sid = r["seq_id"]
        step = int(r["step"])
        ok = r["ok"].strip().lower() == "true"
        reused = r["session_reused"].strip().lower() == "true"
        viol = r["policy_violation"].strip().lower() == "true"

        seq_bytes[(net, pol)][sid] += int(r["tls_bytes_tx"]) + int(r["tls_bytes_rx"])
        seq_cpu[(net, pol)][sid] += float(r["cpu_total_ms"])
        seq_rss[(net, pol)][sid] = max(seq_rss[(net, pol)][sid], int(r["peak_rss_kb"]))
        is_fresh = ok and (not reused) and (r["negotiated_group"] == "X25519MLKEM768")
        if is_fresh:
            seq_fresh[(net, pol)][sid] += 1

        if step > 0:
            ok_counts[(net, pol)][1] += 1
            first_ok_counts[(net, pol)][1] += 1
            r_cnt = int(r.get("retries", 0))
            retry_counts[(net, pol)] += r_cnt
            failed_att_counts[(net, pol)] += int(r.get("failed_attempts", 0))
            if ok and r_cnt == 0:
                first_ok_counts[(net, pol)][0] += 1
            ah_vals[(net, pol)].append(float(r.get("fresh_hybrid_age_before_sec", 0.0)))
            if ok:
                val = float(r["total_ttfa_ms"])
                ok_counts[(net, pol)][0] += 1
                seq_ttfa[(net, pol)][sid].append(val)
                paired_ttfa[(net, pol)][(wld, sd)].append(val)
                paired_ttfa_by_w[(wld, net, pol)][sd].append(val)
            if viol:
                viol_counts[(net, pol)] += 1
            dec_times[(net, pol)].append(float(r["decision_time_ms"]))

            if net == "N4" and 7 <= step <= 11:
                if ok:
                    val = float(r["total_ttfa_ms"])
                    n4_imp_ttfa[pol][sid].append(val)
                    paired_n4_imp[pol][(wld, sd)].append(val)
                if is_fresh:
                    n4_imp_fresh[pol][sid] += 1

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
            avg_rss = statistics.mean(seq_rss[k].values()) if seq_rss[k] else 0.0
            avg_f = statistics.mean(seq_fresh[k].values()) if seq_fresh[k] else 0.0
            ok_c, tot_c = ok_counts[k]
            ok_pct = (100.0 * ok_c / tot_c) if tot_c else 0.0
            fok_c, ftot_c = first_ok_counts[k]
            first_ok_pct = (100.0 * fok_c / ftot_c) if ftot_c else 0.0
            mean_ah = statistics.mean(ah_vals[k]) if ah_vals[k] else 0.0
            max_ah = max(ah_vals[k]) if ah_vals[k] else 0.0
            avg_dt = statistics.mean(dec_times[k]) if dec_times[k] else 0.0
            summary.append({
                "network": net, "policy": pol,
                "med_ttfa_ms": round(med, 2),
                "p95_ttfa_ms": round(p95, 2),
                "p95_ci95_lo": round(ci_lo, 2),
                "p95_ci95_hi": round(ci_hi, 2),
                "mean_seq_bytes": round(avg_b, 0),
                "mean_seq_cpu_ms": round(avg_cpu, 2),
                "mean_peak_rss_kb": round(avg_rss, 0),
                "mean_fresh_hybrids_per_seq": round(avg_f, 2),
                "mean_ah_sec": round(mean_ah, 2),
                "max_ah_sec": round(max_ah, 2),
                "mean_decision_ms": round(avg_dt, 4),
                "retries": retry_counts[k],
                "failed_attempts": failed_att_counts[k],
                "first_attempt_ok_pct": round(first_ok_pct, 2),
                "ok_pct": round(ok_pct, 2),
                "policy_violations": viol_counts[k],
            })

    out_csv = OUT_DIR / "phase_c_summary.csv"
    with out_csv.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(summary[0].keys()))
        writer.writeheader()
        writer.writerows(summary)

    md = [
        "# Phase C v3 (O3 / RQ3) Objective Comparative Evaluation Report — Deliverable D3",
        "",
        f"Source dataset: `{in_path}` (**{len(rows)}** total TLS steps across 800 seeded sequences; reconnect steps 1..12 analyzed with 2,000-iteration sequence-block bootstrap 95% CIs).",
        "",
        "## 1. Full Policy Comparison Across N1–N4",
        "",
        "| Net | Policy | Med TTFA (ms) | p95 TTFA (ms) | p95 95% Block-Bootstrap CI | Seq Bytes | Seq CPU (ms) | Peak RSS (KB) | Fresh/Seq | Mean A_h (s) | 1st-Try OK% | Final OK% | Retries | Viol |",
        "| :--- | :--- | ---: | ---: | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for s in summary:
        md.append(
            f"| {s['network']} | **{s['policy']}** | {s['med_ttfa_ms']:.2f} | {s['p95_ttfa_ms']:.2f} | "
            f"[{s['p95_ci95_lo']:.2f}, {s['p95_ci95_hi']:.2f}] | {s['mean_seq_bytes']:.0f} | "
            f"{s['mean_seq_cpu_ms']:.1f} | {s['mean_peak_rss_kb']:.0f} | {s['mean_fresh_hybrids_per_seq']:.2f} | "
            f"{s['mean_ah_sec']:.1f} | {s['first_attempt_ok_pct']:.2f}% | {s['ok_pct']:.2f}% | {s['retries']} | {s['policy_violations']} |"
        )

    md += [
        "",
        "## 2. Redesigned N4 Impaired-Window Analysis (Steps 7..11 Under Impaired N3)",
        "",
        "Tests whether proactive refresh during favorable `N1` (Steps 0..6) avoids costly mandatory full handshakes during impaired `N3` (Steps 7..11):",
        "",
        "| Policy | Impaired-Window Med TTFA (ms) | Impaired-Window p95 TTFA (ms) | p95 95% CI | Avg FULL Handshakes Inside Impaired N3 Window |",
        "| :--- | ---: | ---: | :--- | ---: |",
    ]
    for pol in POLICIES:
        vals = [v for ls in n4_imp_ttfa[pol].values() for v in ls]
        ci_lo, ci_hi = seq_block_bootstrap_p95(n4_imp_ttfa[pol])
        n_seqs = len(seq_bytes[("N4", pol)])
        avg_imp_f = sum(n4_imp_fresh[pol].values()) / max(n_seqs, 1)
        md.append(
            f"| **{pol}** | {statistics.median(vals) if vals else 0.0:.2f} | {percentile(vals, 95):.2f} | "
            f"[{ci_lo:.2f}, {ci_hi:.2f}] | {avg_imp_f:.2f} |"
        )

    lookup = {(s["network"], s["policy"]): s for s in summary}

    md += [
        "",
        "## 3. Paired Seed-Block Bootstrap 95% Confidence Intervals for p95 Differences (V2-07)",
        "",
        "If the 95% CI includes `0`, the observed p95 difference is **descriptive only (not statistically established at α = 0.05)**.",
        "",
        "| Scope | Comparison | Observed p95 Δ (ms) | Paired 95% Bootstrap CI (ms) | Statistical Status |",
        "| :--- | :--- | ---: | :--- | :--- |",
    ]
    for net in NETWORKS:
        for comp in ("B2", "B3", "P_ablation"):
            d, lo, hi = paired_seed_block_bootstrap_p95_diff(paired_ttfa[(net, "P")], paired_ttfa[(net, comp)])
            stat = "Excludes 0 (Significant)" if (hi < 0 or lo > 0) else "Spans 0 (Descriptive only)"
            md.append(f"| Combined `{net}` | `P − {comp}` | {d:+.2f} | [{lo:+.2f}, {hi:+.2f}] | {stat} |")
    for comp in ("B2", "B3", "P_ablation"):
        d, lo, hi = paired_seed_block_bootstrap_p95_diff(paired_n4_imp["P"], paired_n4_imp[comp])
        stat = "Excludes 0 (Significant)" if (hi < 0 or lo > 0) else "Spans 0 (Descriptive only)"
        md.append(f"| `N4` Impaired (Steps 7–11) | `P − {comp}` | {d:+.2f} | [{lo:+.2f}, {hi:+.2f}] | {stat} |")
    for wld in ("W1", "W2"):
        for comp in ("B2", "B3"):
            d, lo, hi = paired_seed_block_bootstrap_p95_diff(paired_ttfa_by_w[(wld, "N4", "P")], paired_ttfa_by_w[(wld, "N4", comp)])
            stat = "Excludes 0 (Significant)" if (hi < 0 or lo > 0) else "Spans 0 (Descriptive only)"
            md.append(f"| Stratified `{wld}` `N4` | `P − {comp}` | {d:+.2f} | [{lo:+.2f}, {hi:+.2f}] | {stat} |")

    (OUT_DIR / "phase_c_report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    colors = ["#ef4444", "#f59e0b", "#64748b", "#10b981", "#6366f1"]
    mat_p95 = [[lookup[(n, p)]["p95_ttfa_ms"] for p in POLICIES] for n in NETWORKS]
    mat_bytes = [[lookup[(n, p)]["mean_seq_bytes"] for p in POLICIES] for n in NETWORKS]
    write_policy_svg(
        OUT_DIR / "fig_rq3_p95_ttfa.svg",
        "RQ3 (v3): p95 Time-to-First-Ack (TTFA) Across Hybrid Session Policies",
        "p95 TTFA (ms)", NETWORKS, POLICIES, mat_p95, colors,
    )
    write_policy_svg(
        OUT_DIR / "fig_rq3_seq_bytes.svg",
        "RQ3 (v3): Mean Total TLS Bytes per Sequence (13 Connections)",
        "TLS Bytes per Sequence (TX + RX)", NETWORKS, POLICIES, mat_bytes, colors,
    )

    print(f"[Phase C v3 Analysis] Wrote {out_csv}, phase_c_report.md, and 2 SVG figures in {OUT_DIR}")


if __name__ == "__main__":
    main()
