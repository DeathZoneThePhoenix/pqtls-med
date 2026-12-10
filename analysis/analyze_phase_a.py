#!/usr/bin/env python3
"""
RQ1 / Phase A Statistical Analysis & Vector Figure Generator (Deliverable D1)
Zero external dependencies — runs identically on Windows and Linux.
"""

import csv
import math
import random
import statistics
from collections import defaultdict
from pathlib import Path

INPUT_CSV = Path("results_v3/phase_a_baseline.csv")
OUT_DIR = Path("analysis/outputs_v3")


def percentile(vals, p):
    if not vals:
        return 0.0
    s = sorted(vals)
    k = (len(s) - 1) * (p / 100.0)
    lo, hi = math.floor(k), math.ceil(k)
    if lo == hi:
        return s[int(k)]
    return s[lo] + (s[hi] - s[lo]) * (k - lo)


def bootstrap_ci(vals, stat_fn, n_boot=2000, seed=42):
    if not vals:
        return (0.0, 0.0)
    rng = random.Random(seed)
    n = len(vals)
    boots = [stat_fn([vals[rng.randrange(n)] for _ in range(n)]) for _ in range(n_boot)]
    return (percentile(boots, 2.5), percentile(boots, 97.5))


def write_grouped_bar_svg(out_path, title, ylabel, groups, series_names, data_matrix, colors):
    """Generates a clean publication-grade SVG grouped bar chart."""
    w, h = 860, 440
    ml, mr, mt, mb = 78, 30, 62, 85
    pw, ph = w - ml - mr, h - mt - mb

    max_val = max((v for row in data_matrix for v in row), default=1.0)
    max_val = max(max_val * 1.15, 1.0)

    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
        '<style>text{font-family:Segoe UI,Arial,sans-serif;fill:#1f2937;}</style>',
        f'<rect width="{w}" height="{h}" fill="#ffffff"/>',
        f'<text x="{w/2}" y="28" text-anchor="middle" font-size="16" font-weight="bold">{title}</text>',
        f'<text x="20" y="{mt + ph/2}" text-anchor="middle" font-size="12" transform="rotate(-90 20 {mt + ph/2})">{ylabel}</text>',
    ]

    # Grid lines
    for i in range(6):
        val = max_val * i / 5.0
        y = mt + ph - (val / max_val) * ph
        lines.append(f'<line x1="{ml}" y1="{y:.1f}" x2="{ml+pw}" y2="{y:.1f}" stroke="#e5e7eb" stroke-width="1"/>')
        lines.append(f'<text x="{ml-8}" y="{y+4:.1f}" text-anchor="end" font-size="11">{val:.1f}</text>')

    lines.append(f'<line x1="{ml}" y1="{mt}" x2="{ml}" y2="{mt+ph}" stroke="#374151" stroke-width="1.5"/>')
    lines.append(f'<line x1="{ml}" y1="{mt+ph}" x2="{ml+pw}" y2="{mt+ph}" stroke="#374151" stroke-width="1.5"/>')

    n_g = len(groups)
    n_s = len(series_names)
    group_w = pw / max(n_g, 1)
    bar_w = (group_w * 0.76) / max(n_s, 1)
    pad = group_w * 0.12

    for gi, gname in enumerate(groups):
        gx = ml + gi * group_w + pad
        for si in range(n_s):
            val = data_matrix[gi][si]
            bh = (val / max_val) * ph
            bx = gx + si * bar_w
            by = mt + ph - bh
            lines.append(
                f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bar_w-2:.1f}" height="{bh:.1f}" '
                f'fill="{colors[si]}" rx="2"/>'
            )
            if bh > 14:
                lines.append(
                    f'<text x="{bx + (bar_w-2)/2:.1f}" y="{by-4:.1f}" text-anchor="middle" font-size="9.5">{val:.1f}</text>'
                )
        lines.append(
            f'<text x="{ml + gi*group_w + group_w/2:.1f}" y="{mt+ph+20}" text-anchor="middle" font-size="12" font-weight="600">{gname}</text>'
        )

    # Legend
    lx = ml + 10
    ly = h - 24
    for si, sname in enumerate(series_names):
        lines.append(f'<rect x="{lx}" y="{ly-10}" width="12" height="12" fill="{colors[si]}" rx="2"/>')
        lines.append(f'<text x="{lx+17}" y="{ly}" font-size="11">{sname}</text>')
        lx += len(sname) * 6.8 + 38

    lines.append("</svg>")
    out_path.write_text("\n".join(lines), encoding="utf-8")


def main():
    if not INPUT_CSV.exists():
        print(f"[Phase A Analysis] Missing {INPUT_CSV}")
        return

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    rows = list(csv.DictReader(INPUT_CSV.open(newline="", encoding="utf-8")))

    by_cell = defaultdict(list)
    by_mode_group = defaultdict(list)
    for r in rows:
        ok = r["ok"].strip().lower() == "true"
        key = (r["workload"], r["network"], r["origin_group"], r["attempt_mode"])
        by_cell[key].append((ok, r))
        by_mode_group[(r["origin_group"], r["attempt_mode"])].append((ok, r))

    summary_rows = []
    workloads = ["W1", "W2"]
    networks = sorted({r["network"] for r in rows})
    groups_alg = ["X25519", "X25519MLKEM768"]
    modes = ["full", "resume"]

    for w in workloads:
        for n in networks:
            for g in groups_alg:
                for m in modes:
                    items = by_cell[(w, n, g, m)]
                    # F13: For resume mode, strictly require actual session_reused==True
                    if m == "resume":
                        ok_rows = [r for ok, r in items if ok and r.get("session_reused", "").strip().lower() == "true"]
                        fallback_rows = [r for ok, r in items if ok and r.get("session_reused", "").strip().lower() != "true"]
                    else:
                        ok_rows = [r for ok, r in items if ok]
                        fallback_rows = []
                    n_tot = len(items)
                    n_ok = len(ok_rows)
                    hs = [float(r["tls_handshake_ms"]) for r in ok_rows]
                    ttfa = [float(r["ttfa_ms"]) for r in ok_rows]
                    byt = [int(r["tls_bytes_tx"]) + int(r["tls_bytes_rx"]) for r in ok_rows]
                    cpu = [float(r["cpu_total_ms"]) for r in ok_rows]
                    rss = [int(r["peak_rss_kb"]) for r in ok_rows]
                    retx = [int(r["tcp_retrans"]) for r in ok_rows]

                    med_ttfa = statistics.median(ttfa) if ttfa else 0.0
                    ci_lo, ci_hi = bootstrap_ci(ttfa, statistics.median) if ttfa else (0.0, 0.0)
                    p95_ttfa = percentile(ttfa, 95)

                    summary_rows.append({
                        "workload": w, "network": n, "origin_group": g, "attempt_mode": m,
                        "n_total": n_tot, "ok_pct": round(100.0 * n_ok / n_tot, 2) if n_tot else 0.0,
                        "med_hs_ms": round(statistics.median(hs), 2) if hs else 0.0,
                        "med_ttfa_ms": round(med_ttfa, 2),
                        "ttfa_ci95_lo": round(ci_lo, 2),
                        "ttfa_ci95_hi": round(ci_hi, 2),
                        "p95_ttfa_ms": round(p95_ttfa, 2),
                        "mean_tls_bytes": round(statistics.mean(byt), 1) if byt else 0.0,
                        "mean_cpu_ms": round(statistics.mean(cpu), 2) if cpu else 0.0,
                        "mean_rss_kb": round(statistics.mean(rss), 1) if rss else 0.0,
                        "mean_retrans": round(statistics.mean(retx), 3) if retx else 0.0,
                    })

    out_csv = OUT_DIR / "phase_a_summary.csv"
    with out_csv.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(summary_rows[0].keys()))
        writer.writeheader()
        writer.writerows(summary_rows)

    # Pairwise overhead summary: Hybrid vs Classical for Full and Resumed
    lookup = {(r["workload"], r["network"], r["origin_group"], r["attempt_mode"]): r for r in summary_rows}
    md_lines = [
        "# Phase A (O1 / RQ1) Baseline Benchmark Analysis — Deliverable D1",
        "",
        f"Analyzed **{len(rows)}** TLS connections (**{len(rows)//2}** matched full+resume pairs) from `results/phase_a_baseline.csv`.",
        "",
        "## 1. Hybrid (`X25519MLKEM768`) vs Classical (`X25519`) Overhead by Scenario",
        "",
        "| Workload | Network | Mode | X25519 Med TTFA (ms) | Hybrid Med TTFA (ms) | Δ TTFA (ms) | Δ TTFA (%) | X25519 Bytes | Hybrid Bytes | Δ Bytes | Hybrid p95 TTFA (ms) |",
        "| :--- | :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]

    for w in workloads:
        for n in networks:
            for m in modes:
                c = lookup[(w, n, "X25519", m)]
                h = lookup[(w, n, "X25519MLKEM768", m)]
                d_ms = h["med_ttfa_ms"] - c["med_ttfa_ms"]
                d_pct = (100.0 * d_ms / c["med_ttfa_ms"]) if c["med_ttfa_ms"] else 0.0
                d_b = h["mean_tls_bytes"] - c["mean_tls_bytes"]
                md_lines.append(
                    f"| {w} | {n} | {m} | {c['med_ttfa_ms']:.2f} | {h['med_ttfa_ms']:.2f} | "
                    f"{d_ms:+.2f} | {d_pct:+.1f}% | {c['mean_tls_bytes']:.0f} | {h['mean_tls_bytes']:.0f} | "
                    f"{d_b:+.0f} | {h['p95_ttfa_ms']:.2f} |"
                )

    # Aggregate full vs resumed savings for Hybrid
    md_lines += [
        "",
        "## 2. Aggregate Summary Across All Scenarios (Combined W1 + W2, N1–N4)",
        "",
        "| Origin Group | Mode | OK % | Median Handshake (ms) | Median TTFA (ms) | 95% Bootstrap CI (ms) | p95 TTFA (ms) | Mean TLS Bytes | Mean CPU (ms) | Mean RSS (KB) |",
        "| :--- | :--- | ---: | ---: | ---: | :--- | ---: | ---: | ---: | ---: |",
    ]

    for g in groups_alg:
        for m in modes:
            items = by_mode_group[(g, m)]
            ok_rows = [r for ok, r in items if ok]
            hs = [float(r["tls_handshake_ms"]) for r in ok_rows]
            ttfa = [float(r["ttfa_ms"]) for r in ok_rows]
            byt = [int(r["tls_bytes_tx"]) + int(r["tls_bytes_rx"]) for r in ok_rows]
            cpu = [float(r["cpu_total_ms"]) for r in ok_rows]
            rss = [int(r["peak_rss_kb"]) for r in ok_rows]
            ci_lo, ci_hi = bootstrap_ci(ttfa, statistics.median)
            md_lines.append(
                f"| `{g}` | {m} | {100.0*len(ok_rows)/len(items):.2f}% | {statistics.median(hs):.2f} | "
                f"{statistics.median(ttfa):.2f} | [{ci_lo:.2f}, {ci_hi:.2f}] | {percentile(ttfa, 95):.2f} | "
                f"{statistics.mean(byt):.0f} | {statistics.mean(cpu):.2f} | {statistics.mean(rss):.0f} |"
            )

    (OUT_DIR / "phase_a_report.md").write_text("\n".join(md_lines) + "\n", encoding="utf-8")

    # SVG Chart 1: Median TTFA across N1-N4 (averaged W1/W2)
    series = ["X25519 Full", "X25519 Resumed", "Hybrid Full", "Hybrid Resumed"]
    colors = ["#60a5fa", "#93c5fd", "#2563eb", "#10b981"]
    mat_ttfa = []
    mat_bytes = []
    for n in networks:
        row_t, row_b = [], []
        for g, m in [("X25519", "full"), ("X25519", "resume"), ("X25519MLKEM768", "full"), ("X25519MLKEM768", "resume")]:
            vals_t = [lookup[(w, n, g, m)]["med_ttfa_ms"] for w in workloads]
            vals_b = [lookup[(w, n, g, m)]["mean_tls_bytes"] for w in workloads]
            row_t.append(statistics.mean(vals_t))
            row_b.append(statistics.mean(vals_b))
        mat_ttfa.append(row_t)
        mat_bytes.append(row_b)

    write_grouped_bar_svg(
        OUT_DIR / "fig_rq1_ttfa_comparison.svg",
        "RQ1: Median Time-to-First-Ack (TTFA) — Classical vs Hybrid TLS 1.3",
        "Median TTFA (ms)",
        networks, series, mat_ttfa, colors,
    )
    write_grouped_bar_svg(
        OUT_DIR / "fig_rq1_bytes_overhead.svg",
        "RQ1: Mean TLS Bytes Exchanged (TX + RX) — Classical vs Hybrid TLS 1.3",
        "TLS Bytes (TX + RX)",
        networks, series, mat_bytes, colors,
    )

    print(f"[Phase A Analysis] Wrote {out_csv}, phase_a_report.md, and 2 SVG figures in {OUT_DIR}")


if __name__ == "__main__":
    main()
