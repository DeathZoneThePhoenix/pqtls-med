#!/usr/bin/env python3
"""
RQ2 / Phase B Context-Factor Sensitivity & Model Analysis (Deliverable D2)
Zero external dependencies — runs identically on Windows and Linux.
"""

import csv
import json
import statistics
from collections import defaultdict
from pathlib import Path

INPUT_CSV = Path("results_v2/phase_b_pilot.csv")
MODEL_JSON = Path("controller/frozen_model_v2.json")
OUT_DIR = Path("analysis/outputs_v2")


def write_horizontal_bar_svg(out_path, title, xlabel, labels, values, colors):
    w, h = 840, max(300, 110 + len(labels) * 42)
    ml, mr, mt, mb = 220, 60, 56, 55
    pw, ph = w - ml - mr, h - mt - mb
    max_v = max((abs(v) for v in values), default=1.0) * 1.18

    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
        '<style>text{font-family:Segoe UI,Arial,sans-serif;fill:#1f2937;}</style>',
        f'<rect width="{w}" height="{h}" fill="#ffffff"/>',
        f'<text x="{w/2}" y="28" text-anchor="middle" font-size="15.5" font-weight="bold">{title}</text>',
        f'<text x="{ml + pw/2}" y="{h-14}" text-anchor="middle" font-size="12">{xlabel}</text>',
    ]

    for i in range(6):
        val = max_v * i / 5.0
        x = ml + (val / max_v) * pw
        lines.append(f'<line x1="{x:.1f}" y1="{mt}" x2="{x:.1f}" y2="{mt+ph}" stroke="#e5e7eb" stroke-width="1"/>')
        lines.append(f'<text x="{x:.1f}" y="{mt+ph+16}" text-anchor="middle" font-size="10.5">{val:.1f}</text>')

    lines.append(f'<line x1="{ml}" y1="{mt}" x2="{ml}" y2="{mt+ph}" stroke="#374151" stroke-width="1.5"/>')

    row_h = ph / max(len(labels), 1)
    bar_h = row_h * 0.58
    for i, (lbl, val) in enumerate(zip(labels, values)):
        y = mt + i * row_h + (row_h - bar_h) / 2
        bw = (max(val, 0.0) / max_v) * pw
        lines.append(f'<rect x="{ml}" y="{y:.1f}" width="{bw:.1f}" height="{bar_h:.1f}" fill="{colors[i]}" rx="3"/>')
        lines.append(f'<text x="{ml-10}" y="{y + bar_h/2 + 4:.1f}" text-anchor="end" font-size="11.5">{lbl}</text>')
        lines.append(f'<text x="{ml + bw + 6:.1f}" y="{y + bar_h/2 + 4:.1f}" font-size="11" font-weight="600">{val:+.2f} ms</text>')

    lines.append("</svg>")
    out_path.write_text("\n".join(lines), encoding="utf-8")


def main():
    if not INPUT_CSV.exists():
        print(f"[Phase B Analysis] Missing {INPUT_CSV}")
        return

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    rows = list(csv.DictReader(INPUT_CSV.open(newline="", encoding="utf-8")))
    model = json.loads(MODEL_JSON.read_text(encoding="utf-8")) if MODEL_JSON.exists() else {}

    grouped = defaultdict(lambda: {"full": [], "resume": []})
    for r in rows:
        if r["ok"].strip().lower() != "true":
            continue
        key = (r["study_part"], r["factor"], r["level"])
        grouped[key][r["attempt_mode"]].append(float(r["ttfa_ms"]))

    summary = []
    for (part, factor, level), d in sorted(grouped.items()):
        med_f = statistics.median(d["full"]) if d["full"] else 0.0
        med_r = statistics.median(d["resume"]) if d["resume"] else 0.0
        delta = med_f - med_r
        summary.append({
            "study_part": part, "factor": factor, "level": level,
            "n_full": len(d["full"]), "n_resume": len(d["resume"]),
            "med_full_ttfa_ms": round(med_f, 2),
            "med_resume_ttfa_ms": round(med_r, 2),
            "delta_full_minus_resume_ms": round(delta, 2),
        })

    out_csv = OUT_DIR / "phase_b_sensitivity.csv"
    with out_csv.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(summary[0].keys()))
        writer.writeheader()
        writer.writerows(summary)

    md = [
        "# Phase B (O2 / RQ2) Context-Factor Sensitivity & Cost Model Report — Deliverable D2",
        "",
        f"Analyzed **{len(rows)}** pilot connections from `results/phase_b_pilot.csv` and frozen model `controller/frozen_model.json`.",
        "",
        "## 1. One-Factor-at-a-Time (OFAT) & Pilot Sensitivity Table",
        "",
        "| Study Part | Factor | Level | Med Full TTFA (ms) | Med Resumed TTFA (ms) | Full − Resumed Δ (ms) |",
        "| :--- | :--- | :--- | ---: | ---: | ---: |",
    ]
    for s in summary:
        md.append(
            f"| {s['study_part']} | `{s['factor']}` | `{s['level']}` | "
            f"{s['med_full_ttfa_ms']:.2f} | {s['med_resume_ttfa_ms']:.2f} | {s['delta_full_minus_resume_ms']:+.2f} |"
        )

    if model:
        md += [
            "",
            "## 2. Frozen Linear Cost Model (`controller/frozen_model.json`)",
            "",
            f"- **Goodness of Fit**: $R^2_{{\\text{{full}}}} = {model.get('r2_full')}$, $R^2_{{\\text{{resume}}}} = {model.get('r2_resume')}$",
            f"- **Freshness Penalty ($\\lambda$)**: `{model.get('lambda_ms')} ms`",
            f"- **Informative Context Inputs**: `{', '.join(model.get('informative_factors', []))}`",
            f"- **Uninformative Cost Inputs (reported transparently)**: `{', '.join(model.get('uninformative_cost_factors', []))}`",
            "",
            "| Feature | $\\beta_{\\text{full}}$ | $\\beta_{\\text{resume}}$ | $\\Delta \\beta$ (Full − Resume) |",
            "| :--- | ---: | ---: | ---: |",
        ]
        for fname, bf, br in zip(model["feature_names"], model["beta_full"], model["beta_resume"]):
            md.append(f"| `{fname}` | {bf:.4f} | {br:.4f} | {bf - br:+.4f} |")

    (OUT_DIR / "phase_b_report.md").write_text("\n".join(md) + "\n", encoding="utf-8")

    # SVG Chart: OFAT Full-vs-Resumed Delta
    ofat_rows = [s for s in summary if s["study_part"] == "ofat"]
    labels = [f"{s['factor']} = {s['level']}" for s in ofat_rows]
    vals = [s["delta_full_minus_resume_ms"] for s in ofat_rows]
    colors = ["#2563eb" if v >= 5.0 else "#94a3b8" for v in vals]
    write_horizontal_bar_svg(
        OUT_DIR / "fig_rq2_sensitivity.svg",
        "RQ2: Full Hybrid − Resumed TTFA Savings (Δ ms) Across Single-Factor Levels",
        "Median Latency Saving: Full Hybrid − 1-RTT Resumed (ms)",
        labels, vals, colors,
    )

    print(f"[Phase B Analysis] Wrote {out_csv}, phase_b_report.md, and fig_rq2_sensitivity.svg in {OUT_DIR}")


if __name__ == "__main__":
    main()
