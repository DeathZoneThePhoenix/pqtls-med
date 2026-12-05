# Out-of-Sample Cost Model Validation (Stage 4 / Task 4.2)

Model `controller/frozen_model_v2.json` was fitted **exclusively** on Phase B pilot data (`results_v2/phase_b_pilot.csv`, $R^2_{\text{full}}=0.9998$, $R^2_{\text{resume}}=0.9995$) and validated here against **independent held-out Phase A** (`results_v2/phase_a_baseline.csv`) and **held-out Phase C** (`results_v2/phase_c_eval.csv`) measurements.

## 1. Held-Out Phase A Cell-Level Validation (Predicted vs. Observed Median TTFA)

| Workload | Network | Mode | Predicted TTFA (ms) | Observed Median TTFA (ms) | Error (Pred − Obs, ms) | Abs Error (%) |
| :--- | :--- | :--- | ---: | ---: | ---: | ---: |
| W1 | N1 | full | 25.48 | 23.47 | +2.01 | 8.57% |
| W1 | N1 | resume | 23.72 | 23.95 | -0.23 | 0.96% |
| W1 | N2 | full | 171.74 | 174.09 | -2.36 | 1.35% |
| W1 | N2 | resume | 166.65 | 175.88 | -9.24 | 5.25% |
| W1 | N3 | full | 356.43 | 362.53 | -6.10 | 1.68% |
| W1 | N3 | resume | 344.83 | 352.93 | -8.10 | 2.30% |
| W2 | N1 | full | 25.22 | 23.35 | +1.87 | 7.99% |
| W2 | N1 | resume | 25.78 | 20.83 | +4.95 | 23.76% |
| W2 | N2 | full | 171.48 | 177.30 | -5.83 | 3.29% |
| W2 | N2 | resume | 168.71 | 173.18 | -4.47 | 2.58% |
| W2 | N3 | full | 356.17 | 376.35 | -20.17 | 5.36% |
| W2 | N3 | resume | 346.89 | 351.33 | -4.44 | 1.26% |

## 2. Out-of-Sample Summary Metrics

- **Held-Out Phase A (12 cells, 240 hybrid connections)**: MAE(Full) = **6.39 ms**, MAE(Resume) = **5.24 ms**, Overall RMSE = **7.67 ms**, Out-of-Sample **$R^2 = 0.99692$**.
- **Held-Out Phase C (12 cells, 10,400 steps)**: Cell-median MAE = **5.82 ms**, Out-of-Sample **$R^2 = 0.99775$**.

## 3. Sample Size Justification From Pilot Variability (Stage 5 / Task 5.3)

- From Phase B pilot observations (`results_v2/phase_b_pilot.csv`), the standard deviation of single-connection TTFA under clean `N1` is ~`2–5 ms`, moderate `N2` is ~`10–20 ms`, and impaired `N3` (with 3% packet loss) is ~`80–150 ms`.
- Using $n = 20$ independent seeded sequences per `(workload, network, policy)` cell (40 sequences per `(network, policy)` combined = **800 independent sequences / 10,400 steps**), the standard error of sequence-level means is reduced by $\sqrt{40} \approx 6.3\times$, yielding well-resolved 2,000-iteration sequence-block bootstrap 95% confidence intervals.
