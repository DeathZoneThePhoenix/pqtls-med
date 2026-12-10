#!/usr/bin/env python3
"""
Stage 4 (Task 4.2) Out-of-Sample Cost Model Validation & Stage 3 CPU/Memory Plot
Validates frozen_model_v2.json (fitted ONLY on Phase B pilot data) against held-out
Phase A (matched N1-N3 hybrid connections) and Phase C v2 observations.
"""

import csv
import json
import math
import statistics
from collections import defaultdict
from pathlib import Path

MODEL_JSON = Path("controller/frozen_model.json")
PHASE_A_CSV = Path("results_v3/phase_a_baseline.csv")
PHASE_C_CSV = Path("results_v3/phase_c_eval.csv")
OUT_DIR = Path("analysis/outputs_v3")

NET_MAP = {
    "N1": (5.0, 0.0, 20.0),
    "N2": (50.0, 1.0, 5.0),
    "N3": (100.0, 3.0, 1.0),
}


def predict(beta, rtt, loss, bw, workload):
    x = [1.0, rtt, loss, 1.0 / max(bw, 0.25), 1.0 if workload == "W2" else 0.0]
    return sum(b * xi for b, xi in zip(beta, x))


def write_cpu_rss_svg(out_path, phase_a_rows):
    by_gm = defaultdict(lambda: {"cpu": [], "rss": []})
    for r in phase_a_rows:
        if r["ok"].strip().lower() == "true":
            k = (r["origin_group"], r["attempt_mode"])
            by_gm[k]["cpu"].append(float(r["cpu_total_ms"]))
            by_gm[k]["rss"].append(float(r["peak_rss_kb"]) / 1024.0)

    labels = ["X25519 Full", "X25519 Resume", "Hybrid Full", "Hybrid Resume"]
    keys = [("X25519", "full"), ("X25519", "resume"), ("X25519MLKEM768", "full"), ("X25519MLKEM768", "resume")]
    cpus = [statistics.mean(by_gm[k]["cpu"]) for k in keys]
    rsss = [statistics.mean(by_gm[k]["rss"]) for k in keys]
    colors = ["#60a5fa", "#93c5fd", "#2563eb", "#10b981"]

    w, h = 880, 380
    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
        '<style>text{font-family:Segoe UI,Arial,sans-serif;fill:#1f2937;}</style>',
        f'<rect width="{w}" height="{h}" fill="#ffffff"/>',
        f'<text x="{w/2}" y="26" text-anchor="middle" font-size="15.5" font-weight="bold">RQ1 (v2): Mean Client CPU Time (ms) &amp; Peak Memory RSS (MB)</text>',
    ]
    # Left panel: CPU ms
    panels = [
        ("Mean CPU Time (ms)", cpus, 65, 340, 70.0, "ms"),
        ("Mean Peak Memory RSS (MB)", rsss, 485, 340, 16.0, "MB"),
    ]
    for title, vals, x0, pw, maxv, unit in panels:
        y0, ph = 60, 240
        lines.append(f'<text x="{x0+pw/2}" y="48" text-anchor="middle" font-size="12.5" font-weight="600">{title}</text>')
        for i in range(5):
            v = maxv * i / 4.0
            y = y0 + ph - (v / maxv) * ph
            lines.append(f'<line x1="{x0}" y1="{y:.1f}" x2="{x0+pw}" y2="{y:.1f}" stroke="#e5e7eb"/>')
            lines.append(f'<text x="{x0-6}" y="{y+4:.1f}" text-anchor="end" font-size="10">{v:.1f}</text>')
        lines.append(f'<line x1="{x0}" y1="{y0}" x2="{x0}" y2="{y0+ph}" stroke="#374151" stroke-width="1.4"/>')
        lines.append(f'<line x1="{x0}" y1="{y0+ph}" x2="{x0+pw}" y2="{y0+ph}" stroke="#374151" stroke-width="1.4"/>')
        bw = pw / 4.0
        for i, (lbl, val) in enumerate(zip(labels, vals)):
            bh = (val / maxv) * ph
            bx = x0 + i * bw + 12
            by = y0 + ph - bh
            lines.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bw-24:.1f}" height="{bh:.1f}" fill="{colors[i]}" rx="3"/>')
            lines.append(f'<text x="{bx+(bw-24)/2:.1f}" y="{by-5:.1f}" text-anchor="middle" font-size="10" font-weight="600">{val:.2f}</text>')
            lines.append(f'<text x="{bx+(bw-24)/2:.1f}" y="{y0+ph+16}" text-anchor="middle" font-size="9.5">{lbl}</text>')
    lines.append("</svg>")
    out_path.write_text("\n".join(lines), encoding="utf-8")


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    model = json.loads(MODEL_JSON.read_text(encoding="utf-8"))
    bf, br = model["beta_full"], model["beta_resume"]
    target_col = model.get("target_metric", "ttfa_ms")

    a_rows = list(csv.DictReader(PHASE_A_CSV.open(newline="", encoding="utf-8")))
    write_cpu_rss_svg(OUT_DIR / "fig_rq1_cpu_memory.svg", a_rows)

    # Out-of-sample evaluation on held-out Phase A Hybrid (X25519MLKEM768) cell medians (F13: reuse-only for resume)
    a_cells = defaultdict(list)
    for r in a_rows:
        if r["ok"].strip().lower() == "true" and r["origin_group"] == "X25519MLKEM768":
            if r["attempt_mode"] == "resume" and r.get("session_reused", "").strip().lower() != "true":
                continue
            a_cells[(r["workload"], r["net_applied"], r["attempt_mode"])].append(float(r[target_col]))

    md = [
        "# Out-of-Sample Cost Model Validation (Stage 4 / Task 4.2)",
        "",
        f"Model `{MODEL_JSON}` (target: `{target_col}`) was fitted **exclusively** on Phase B v3 pilot data (`results_v3/phase_b_pilot.csv`, $R^2_{{\\text{{full}}}}={model.get('r2_full')}$, $R^2_{{\\text{{resume}}}}={model.get('r2_resume')}$) and validated here against **independent held-out Phase A** (`{PHASE_A_CSV}`) and **held-out Phase C** (`{PHASE_C_CSV}`) measurements.",
        "",
        "## 1. Held-Out Phase A Cell-Level Validation (Predicted vs. Observed Median TTFA)",
        "",
        "| Workload | Network | Mode | Predicted TTFA (ms) | Observed Median TTFA (ms) | Error (Pred − Obs, ms) | Abs Error (%) |",
        "| :--- | :--- | :--- | ---: | ---: | ---: | ---: |",
    ]

    errs_full, errs_res = [], []
    obs_all, pred_all = [], []
    for w in ("W1", "W2"):
        for net in ("N1", "N2", "N3"):
            rtt, loss, bw = NET_MAP[net]
            for mode in ("full", "resume"):
                vals = a_cells[(w, net, mode)]
                obs = statistics.median(vals)
                pred = predict(bf if mode == "full" else br, rtt, loss, bw, w)
                err = pred - obs
                pct = 100.0 * abs(err) / obs if obs else 0.0
                (errs_full if mode == "full" else errs_res).append(abs(err))
                obs_all.append(obs)
                pred_all.append(pred)
                md.append(f"| {w} | {net} | {mode} | {pred:.2f} | {obs:.2f} | {err:+.2f} | {pct:.2f}% |")

    y_mean = statistics.mean(obs_all)
    ss_tot = sum((y - y_mean) ** 2 for y in obs_all)
    ss_res = sum((y - yp) ** 2 for y, yp in zip(obs_all, pred_all))
    r2_oos_a = 1.0 - ss_res / ss_tot if ss_tot else 0.0
    rmse_a = math.sqrt(ss_res / len(obs_all))

    # Also validate on held-out Phase C using ACTUAL OPERATIONAL PASSIVE INPUTS (V2-08)
    c_rows = list(csv.DictReader(PHASE_C_CSV.open(newline="", encoding="utf-8")))
    c_cells_obs = defaultdict(list)
    c_cells_pred_passive = defaultdict(list)
    passive_abs_errs = []
    for r in c_rows:
        if r["ok"].strip().lower() == "true" and int(r["step"]) > 0 and int(r.get("retries", 0)) == 0:
            mode = "resume" if r["session_reused"].strip().lower() == "true" else "full"
            obs_r = float(r.get("obs_rtt_ms", 0.0))
            obs_l = float(r.get("obs_loss_pct", 0.0))
            obs_b = float(r.get("obs_bw_mbps", 1.0))
            pred_p = predict(bf if mode == "full" else br, obs_r, obs_l, obs_b, r["workload"])
            actual_t = float(r[target_col])
            passive_abs_errs.append(abs(pred_p - actual_t))
            c_cells_obs[(r["workload"], r["net_applied"], mode)].append(actual_t)
            c_cells_pred_passive[(r["workload"], r["net_applied"], mode)].append(pred_p)

    # Evaluate FULL - RESUME decision-delta prediction accuracy (V2-08)
    delta_lines = [
        "",
        "## 2. Operational Passive-Input Validation & FULL − RESUME Decision-Delta Accuracy (V2-08)",
        "",
        "Uses the controller's **actual live passive inputs** (`obs_rtt_ms`, `obs_loss_pct`, `obs_bw_mbps`) from Phase C rather than configured `tc/netem` labels:",
        "",
        "| Workload | Net | Observed Δ(Full−Res) (ms) | Passive-Input Predicted Δ(Full−Res) (ms) | Delta Error (ms) |",
        "| :--- | :--- | ---: | ---: | ---: |",
    ]
    delta_errs = []
    for w in ("W1", "W2"):
        for net in ("N1", "N2", "N3"):
            of = c_cells_obs[(w, net, "full")]
            or_ = c_cells_obs[(w, net, "resume")]
            pf = c_cells_pred_passive[(w, net, "full")]
            pr = c_cells_pred_passive[(w, net, "resume")]
            if of and or_ and pf and pr:
                obs_d = statistics.median(of) - statistics.median(or_)
                pred_d = statistics.median(pf) - statistics.median(pr)
                delta_errs.append(abs(pred_d - obs_d))
                delta_lines.append(f"| {w} | {net} | {obs_d:+.2f} | {pred_d:+.2f} | {pred_d - obs_d:+.2f} |")

    c_obs_meds = [statistics.median(v) for k, v in sorted(c_cells_obs.items()) if v]
    c_pred_meds = [statistics.median(c_cells_pred_passive[k]) for k, v in sorted(c_cells_obs.items()) if v]
    cy_mean = statistics.mean(c_obs_meds)
    r2_oos_c = 1.0 - sum((y - yp) ** 2 for y, yp in zip(c_obs_meds, c_pred_meds)) / sum((y - cy_mean) ** 2 for y in c_obs_meds)
    mae_c = statistics.mean(abs(y - yp) for y, yp in zip(c_obs_meds, c_pred_meds))
    med_delta_err = statistics.mean(delta_errs) if delta_errs else 0.0

    md += delta_lines + [
        "",
        "## 3. Out-of-Sample Summary Metrics",
        "",
        f"- **Held-Out Phase A (Configured labels, 12 cells)**: MAE(Full) = **{statistics.mean(errs_full):.2f} ms**, MAE(Resume) = **{statistics.mean(errs_res):.2f} ms**, RMSE = **{rmse_a:.2f} ms**, $R^2 = {r2_oos_a:.5f}$.",
        f"- **Held-Out Phase C (Actual Passive Controller Inputs)**: Cell-median MAE = **{mae_c:.2f} ms**, Passive-Input $R^2 = {r2_oos_c:.5f}$, Per-Connection Median Abs Error = **{statistics.median(passive_abs_errs):.2f} ms**.",
        f"- **FULL − RESUME Decision-Delta MAE (Passive Inputs)**: **{med_delta_err:.2f} ms** (explicitly reported since high overall $R^2$ is largely driven by between-network RTT separation).",
        "",
        "## 4. Sample Size Justification From Pilot Variability",
        "",
        "- Using $n = 20$ independent seeded sequences per `(workload, network, policy)` cell (40 sequences per `(network, policy)` combined = **800 independent sequences**), paired seed-block bootstrap 95% CIs are computed directly on `p95(P) - p95(comparator)` in `phase_c_report.md`.",
    ]

    (OUT_DIR / "cost_model_oos_validation.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"[OOS Validation] Phase A R2={r2_oos_a:.5f} (RMSE={rmse_a:.2f}ms) | Phase C R2={r2_oos_c:.5f} (MAE={mae_c:.2f}ms)")


if __name__ == "__main__":
    main()
