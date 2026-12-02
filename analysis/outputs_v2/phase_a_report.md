# Phase A (O1 / RQ1) Baseline Benchmark Analysis — Deliverable D1

Analyzed **480** TLS connections (**240** matched full+resume pairs) from `results/phase_a_baseline.csv`.

## 1. Hybrid (`X25519MLKEM768`) vs Classical (`X25519`) Overhead by Scenario

| Workload | Network | Mode | X25519 Med TTFA (ms) | Hybrid Med TTFA (ms) | Δ TTFA (ms) | Δ TTFA (%) | X25519 Bytes | Hybrid Bytes | Δ Bytes | Hybrid p95 TTFA (ms) |
| :--- | :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| W1 | N1 | full | 26.58 | 23.47 | -3.11 | -11.7% | 1760 | 4014 | +2254 | 58.00 |
| W1 | N1 | resume | 21.07 | 23.95 | +2.88 | +13.7% | 1383 | 2559 | +1176 | 84.12 |
| W1 | N2 | full | 169.01 | 174.09 | +5.08 | +3.0% | 1760 | 4014 | +2254 | 193.85 |
| W1 | N2 | resume | 175.13 | 175.88 | +0.75 | +0.4% | 1383 | 2559 | +1176 | 490.13 |
| W1 | N3 | full | 334.25 | 362.53 | +28.28 | +8.5% | 1760 | 4014 | +2254 | 882.70 |
| W1 | N3 | resume | 337.85 | 352.93 | +15.08 | +4.5% | 1383 | 2559 | +1176 | 758.78 |
| W2 | N1 | full | 22.45 | 23.35 | +0.90 | +4.0% | 2528 | 4782 | +2254 | 38.77 |
| W2 | N1 | resume | 20.63 | 20.83 | +0.20 | +1.0% | 2151 | 3327 | +1176 | 31.87 |
| W2 | N2 | full | 176.26 | 177.30 | +1.04 | +0.6% | 2528 | 4782 | +2254 | 254.69 |
| W2 | N2 | resume | 168.37 | 173.18 | +4.81 | +2.9% | 2170 | 3327 | +1157 | 273.96 |
| W2 | N3 | full | 351.41 | 376.35 | +24.94 | +7.1% | 2528 | 4782 | +2254 | 784.80 |
| W2 | N3 | resume | 346.78 | 351.33 | +4.55 | +1.3% | 2151 | 3327 | +1176 | 549.00 |

## 2. Aggregate Summary Across All Scenarios (Combined W1 + W2, N1–N4)

| Origin Group | Mode | OK % | Median Handshake (ms) | Median TTFA (ms) | 95% Bootstrap CI (ms) | p95 TTFA (ms) | Mean TLS Bytes | Mean CPU (ms) | Mean RSS (KB) |
| :--- | :--- | ---: | ---: | ---: | :--- | ---: | ---: | ---: | ---: |
| `X25519` | full | 99.17% | 58.60 | 171.01 | [165.40, 181.48] | 380.27 | 2141 | 51.07 | 12554 |
| `X25519` | resume | 100.00% | 56.79 | 170.24 | [166.00, 180.63] | 492.13 | 1770 | 50.37 | 12543 |
| `X25519MLKEM768` | full | 100.00% | 62.50 | 175.31 | [171.32, 184.90] | 661.58 | 4398 | 52.84 | 12542 |
| `X25519MLKEM768` | resume | 99.17% | 57.80 | 174.28 | [166.91, 180.98] | 508.51 | 2940 | 53.06 | 12594 |
