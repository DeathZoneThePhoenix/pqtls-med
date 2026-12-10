#!/usr/bin/env python3
"""
Fits a transparent Ordinary Least Squares (OLS) cost model for T_full and
T_resume strictly from Phase B pilot data (results/phase_b_pilot.csv), and
freezes the model + policy thresholds (S, H, lambda) into frozen_model.json.
"""

import argparse
import csv
import json
import statistics
from pathlib import Path

PILOT_CSV = Path("results/phase_b_pilot.csv")
OUT_JSON = Path("controller/frozen_model.json")


def solve_linear_system(a_mat, b_vec):
    """Gaussian elimination with partial pivoting (pure Python, no numpy needed)."""
    n = len(b_vec)
    m = [row[:] + [b_vec[i]] for i, row in enumerate(a_mat)]
    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(m[r][col]))
        m[col], m[pivot] = m[pivot], m[col]
        diag = m[col][col]
        if abs(diag) < 1e-12:
            raise ValueError("Singular matrix during OLS fit")
        for c in range(col, n + 1):
            m[col][c] /= diag
        for r in range(n):
            if r != col:
                factor = m[r][col]
                for c in range(col, n + 1):
                    m[r][c] -= factor * m[col][c]
    return [m[i][n] for i in range(n)]


def fit_ols(features, targets):
    """Computes beta = (X^T X + ridge)^-1 X^T y and R^2."""
    p = len(features[0])
    xtx = [[0.0] * p for _ in range(p)]
    xty = [0.0] * p
    for x, y in zip(features, targets):
        for i in range(p):
            xty[i] += x[i] * y
            for j in range(p):
                xtx[i][j] += x[i] * x[j]
    # Tiny numerical stabilizer on non-intercept diagonals
    for i in range(1, p):
        xtx[i][i] += 1e-6

    beta = solve_linear_system(xtx, xty)
    y_mean = statistics.mean(targets)
    ss_tot = sum((y - y_mean) ** 2 for y in targets)
    ss_res = sum((y - sum(b * xi for b, xi in zip(beta, x))) ** 2 for x, y in zip(features, targets))
    r2 = 1.0 - (ss_res / ss_tot) if ss_tot > 0 else 0.0
    return beta, r2


def make_features(rtt_ms, loss_pct, bw_mbps, workload):
    # Feature vector: [intercept, RTT(ms), Loss(%), 1/Bandwidth(1/Mbps), is_W2]
    inv_bw = 1.0 / max(bw_mbps, 0.25)
    is_w2 = 1.0 if workload == "W2" else 0.0
    return [1.0, float(rtt_ms), float(loss_pct), inv_bw, is_w2]


def predict(beta, rtt_ms, loss_pct, bw_mbps, workload):
    x = make_features(rtt_ms, loss_pct, bw_mbps, workload)
    return sum(b * xi for b, xi in zip(beta, x))


def main():
    global PILOT_CSV, OUT_JSON
    parser = argparse.ArgumentParser(description="Fit OLS cost model from Phase B pilot CSV")
    parser.add_argument("--in", dest="in_csv", default=str(PILOT_CSV))
    parser.add_argument("--out", dest="out_json", default=str(OUT_JSON))
    args = parser.parse_args()
    PILOT_CSV = Path(args.in_csv)
    OUT_JSON = Path(args.out_json)
    full_x, full_y = [], []
    res_x, res_y = [], []

    # Group by scenario to fit on robust per-configuration medians (immune to single-seed TCP timeouts)
    grouped = {}
    with PILOT_CSV.open() as f:
        for row in csv.DictReader(f):
            if row["ok"] != "True":
                continue
            mode = row["attempt_mode"]
            if mode == "resume" and row["session_reused"] != "True":
                continue
            key = (
                row["study_part"], row["factor"], row["level"],
                row["workload"], float(row["rtt_cfg_ms"]),
                float(row["loss_cfg_pct"]), float(row["bw_cfg_mbps"]), mode,
            )
            # Fit strictly on TLS handshake setup duration (eliminates identical TCP+App jitter)
            grouped.setdefault(key, []).append(float(row["tls_handshake_ms"]))

    for key, ttfa_vals in grouped.items():
        _, _, _, workload, rtt, loss, bw, mode = key
        med_ttfa = statistics.median(ttfa_vals)
        x = make_features(rtt, loss, bw, workload)
        if mode == "full":
            full_x.append(x)
            full_y.append(med_ttfa)
        else:
            res_x.append(x)
            res_y.append(med_ttfa)

    beta_full, r2_full = fit_ols(full_x, full_y)
    beta_res, r2_res = fit_ols(res_x, res_y)

    # Evaluate frozen predictions across N1, N2, N3 for W1 and W2
    scenarios = {
        "N1": (5.0, 0.0, 20.0),
        "N2": (50.0, 1.0, 5.0),
        "N3": (100.0, 3.0, 1.0),
    }
    deltas = {}
    print("=== Frozen PQTLS-Med Cost Model (Fitted Strictly on Phase B Pilot Data) ===")
    print(f"Features: [intercept, rtt_ms, loss_pct, inv_bw_mbps, is_W2]")
    print(f"  T_full   beta = {[round(v, 4) for v in beta_full]} | R^2 = {r2_full:.4f}")
    print(f"  T_resume beta = {[round(v, 4) for v in beta_res]}  | R^2 = {r2_res:.4f}\n")

    print(f"{'Workload':<8} {'Net':<5} {'Pred FULL(ms)':>14} {'Pred RES(ms)':>13} {'Delta(FULL-RES)':>16}")
    for w in ("W1", "W2"):
        for n, (r, l, b) in scenarios.items():
            tf = predict(beta_full, r, l, b, w)
            tr = predict(beta_res, r, l, b, w)
            d = tf - tr
            deltas[f"{w}_{n}"] = round(d, 3)
            print(f"{w:<8} {n:<5} {tf:>14.2f} {tr:>13.2f} {d:>+16.2f}")

    # Calibrate lambda strictly from pilot N1 vs N3 gaps:
    # At midpoint age (u=0.5 -> u^2=0.25), penalty should exceed N1 gap (~2ms)
    # so stable links refresh early, while staying below N3 gap (~18ms) so impaired links defer.
    avg_delta_n3 = statistics.mean([deltas["W1_N3"], deltas["W2_N3"]])
    lambda_ms = round(max(10.0, 1.25 * avg_delta_n3), 3)

    # Constant pilot-average network context used by the No-Network-Context Ablation
    ablation_ctx = {"rtt_ms": 50.0, "loss_pct": 1.0, "bw_mbps": 5.0}

    frozen = {
        "target_metric": "tls_handshake_ms",
        "feature_names": ["intercept", "rtt_ms", "loss_pct", "inv_bw_mbps", "is_W2"],
        "beta_full": [round(v, 6) for v in beta_full],
        "beta_resume": [round(v, 6) for v in beta_res],
        "r2_full": round(r2_full, 5),
        "r2_resume": round(r2_res, 5),
        "lambda_ms": lambda_ms,
        "ablation_fixed_context": ablation_ctx,
        "informative_factors": ["rtt_ms", "loss_pct", "inv_bw_mbps", "workload_profile"],
        "uninformative_cost_factors": ["reconnection_interval_G_sec"],
        "policy_thresholds": {
            "W1": {"reconnect_gap_sec": 5, "soft_S_sec": 20, "hard_H_sec": 40},
            "W2": {"reconnect_gap_sec": 15, "soft_S_sec": 60, "hard_H_sec": 120},
        },
        "pilot_predicted_deltas_ms": deltas,
    }

    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(frozen, indent=2) + "\n")
    print(f"\nFrozen lambda = {lambda_ms:.3f} ms | Saved to: {OUT_JSON}")


if __name__ == "__main__":
    main()
