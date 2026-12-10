# Out-of-Sample Cost Model Validation (Stage 4 / Task 4.2)

Model `controller\frozen_model.json` (target: `tls_handshake_ms`) was fitted **exclusively** on Phase B v3 pilot data (`results_v3/phase_b_pilot.csv`, $R^2_{\text{full}}=0.99964$, $R^2_{\text{resume}}=0.99943$) and validated here against **independent held-out Phase A** (`results_v3\phase_a_baseline.csv`) and **held-out Phase C** (`results_v3\phase_c_eval.csv`) measurements.

## 1. Held-Out Phase A Cell-Level Validation (Predicted vs. Observed Median TTFA)

| Workload | Network | Mode | Predicted TTFA (ms) | Observed Median TTFA (ms) | Error (Pred − Obs, ms) | Abs Error (%) |
| :--- | :--- | :--- | ---: | ---: | ---: | ---: |
| W1 | N1 | full | 9.03 | 9.17 | -0.14 | 1.49% |
| W1 | N1 | resume | 7.64 | 7.57 | +0.06 | 0.84% |
| W1 | N2 | full | 61.13 | 61.52 | -0.39 | 0.63% |
| W1 | N2 | resume | 57.50 | 57.12 | +0.38 | 0.66% |
| W1 | N3 | full | 136.62 | 134.40 | +2.22 | 1.65% |
| W1 | N3 | resume | 126.62 | 123.88 | +2.75 | 2.22% |
| W2 | N1 | full | 9.66 | 8.84 | +0.83 | 9.35% |
| W2 | N1 | resume | 8.51 | 7.70 | +0.81 | 10.56% |
| W2 | N2 | full | 61.76 | 62.51 | -0.75 | 1.20% |
| W2 | N2 | resume | 58.37 | 58.22 | +0.15 | 0.26% |
| W2 | N3 | full | 137.24 | 131.96 | +5.28 | 4.00% |
| W2 | N3 | resume | 127.50 | 121.79 | +5.71 | 4.69% |

## 2. Operational Passive-Input Validation & FULL − RESUME Decision-Delta Accuracy (V2-08)

Uses the controller's **actual live passive inputs** (`obs_rtt_ms`, `obs_loss_pct`, `obs_bw_mbps`) from Phase C rather than configured `tc/netem` labels:

| Workload | Net | Observed Δ(Full−Res) (ms) | Passive-Input Predicted Δ(Full−Res) (ms) | Delta Error (ms) |
| :--- | :--- | ---: | ---: | ---: |
| W1 | N1 | +1.30 | +1.39 | +0.08 |
| W1 | N2 | +1.82 | +3.68 | +1.86 |
| W1 | N3 | +10.32 | +10.97 | +0.65 |
| W2 | N1 | +1.18 | +1.13 | -0.05 |
| W2 | N2 | +2.76 | +3.66 | +0.90 |
| W2 | N3 | +10.01 | +9.42 | -0.59 |

## 3. Out-of-Sample Summary Metrics

- **Held-Out Phase A (Configured labels, 12 cells)**: MAE(Full) = **1.60 ms**, MAE(Resume) = **1.64 ms**, RMSE = **2.50 ms**, $R^2 = 0.99740$.
- **Held-Out Phase C (Actual Passive Controller Inputs)**: Cell-median MAE = **2.78 ms**, Passive-Input $R^2 = 0.99626$, Per-Connection Median Abs Error = **3.96 ms**.
- **FULL − RESUME Decision-Delta MAE (Passive Inputs)**: **0.69 ms** (explicitly reported since high overall $R^2$ is largely driven by between-network RTT separation).

## 4. Sample Size Justification From Pilot Variability

- Using $n = 20$ independent seeded sequences per `(workload, network, policy)` cell (40 sequences per `(network, policy)` combined = **800 independent sequences**), paired seed-block bootstrap 95% CIs are computed directly on `p95(P) - p95(comparator)` in `phase_c_report.md`.
