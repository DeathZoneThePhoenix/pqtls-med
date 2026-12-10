# Phase A v3 (O1 / RQ1) Baseline Benchmark Analysis — Deliverable D1

Analyzed **480** TLS connections (**240** matched full+resume pairs) from `results_v3\phase_a_baseline.csv`.

## 1. Hybrid (`X25519MLKEM768`) vs Classical (`X25519`) Overhead by Scenario

| Workload | Network | Mode | X25519 Med TTFA (ms) | Hybrid Med TTFA (ms) | Δ TTFA (ms) | Δ TTFA (%) | X25519 Bytes | Hybrid Bytes | Δ Bytes | Hybrid p95 TTFA (ms) |
| :--- | :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| W1 | N1 | full | 22.04 | 21.89 | -0.15 | -0.7% | 1760 | 4014 | +2254 | 64.87 |
| W1 | N1 | resume | 22.66 | 20.83 | -1.83 | -8.1% | 1383 | 2559 | +1176 | 85.28 |
| W1 | N2 | full | 170.94 | 172.91 | +1.97 | +1.2% | 1760 | 4014 | +2254 | 195.47 |
| W1 | N2 | resume | 169.17 | 169.40 | +0.23 | +0.1% | 1383 | 2559 | +1176 | 242.97 |
| W1 | N3 | full | 332.93 | 353.81 | +20.88 | +6.3% | 1760 | 4014 | +2254 | 477.98 |
| W1 | N3 | resume | 341.32 | 350.15 | +8.83 | +2.6% | 1383 | 2559 | +1176 | 1359.65 |
| W2 | N1 | full | 20.99 | 22.19 | +1.20 | +5.7% | 2528 | 4782 | +2254 | 31.31 |
| W2 | N1 | resume | 19.75 | 20.48 | +0.73 | +3.7% | 2151 | 3327 | +1176 | 43.61 |
| W2 | N2 | full | 175.37 | 175.25 | -0.12 | -0.1% | 2528 | 4782 | +2254 | 189.02 |
| W2 | N2 | resume | 165.90 | 173.87 | +7.97 | +4.8% | 2151 | 3327 | +1176 | 293.62 |
| W2 | N3 | full | 337.59 | 373.74 | +36.15 | +10.7% | 2528 | 4782 | +2254 | 870.19 |
| W2 | N3 | resume | 345.31 | 345.06 | -0.25 | -0.1% | 2151 | 3327 | +1176 | 556.69 |

## 2. Aggregate Summary Across Matched Scenarios (Combined W1 + W2, N1–N3)

| Origin Group | Mode | OK % | Median Handshake (ms) | Median TTFA (ms) | 95% Bootstrap CI (ms) | p95 TTFA (ms) | Mean TLS Bytes | Mean CPU (ms) | Mean RSS (KB) |
| :--- | :--- | ---: | ---: | ---: | :--- | ---: | ---: | ---: | ---: |
| `X25519` | full | 99.17% | 58.32 | 174.40 | [164.86, 191.90] | 382.82 | 2147 | 46.35 | 12493 |
| `X25519` | resume | 100.00% | 54.63 | 167.50 | [163.09, 176.93] | 534.36 | 1770 | 46.04 | 12484 |
| `X25519MLKEM768` | full | 100.00% | 61.84 | 173.92 | [168.92, 184.23] | 484.25 | 4398 | 45.08 | 12468 |
| `X25519MLKEM768` | resume | 100.00% | 58.06 | 171.89 | [166.41, 184.90] | 547.67 | 2943 | 44.62 | 12447 |
