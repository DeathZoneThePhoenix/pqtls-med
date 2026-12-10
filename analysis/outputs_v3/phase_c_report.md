# Phase C v2 (O3 / RQ3) Objective Comparative Evaluation Report — Deliverable D3

Source dataset: `results_v3\phase_c_eval.csv` (**10400** total TLS steps across 800 seeded sequences; reconnect steps 1..12 analyzed with 2,000-iteration sequence-block bootstrap 95% CIs).

## 1. Full Policy Comparison Across N1–N4

| Net | Policy | Med TTFA (ms) | p95 TTFA (ms) | p95 95% Block-Bootstrap CI | Seq Bytes | Seq CPU (ms) | Peak RSS (KB) | Fresh/Seq | Mean A_h (s) | 1st-Try OK% | Final OK% | Retries | Viol |
| :--- | :--- | ---: | ---: | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| N1 | **B1** | 22.31 | 56.90 | [44.90, 68.33] | 57173 | 543.0 | 12728 | 13.00 | 10.0 | 99.79% | 100.00% | 1 | 0 |
| N1 | **B2** | 21.36 | 59.90 | [50.68, 78.43] | 44079 | 535.6 | 12736 | 4.00 | 24.9 | 99.58% | 100.00% | 2 | 0 |
| N1 | **B3** | 20.93 | 56.78 | [46.06, 63.80] | 41169 | 534.4 | 12700 | 2.00 | 38.4 | 100.00% | 100.00% | 0 | 0 |
| N1 | **P** | 21.52 | 62.41 | [52.60, 73.24] | 42588 | 543.4 | 12732 | 2.98 | 34.8 | 99.79% | 100.00% | 1 | 0 |
| N1 | **P_ablation** | 21.16 | 58.40 | [49.05, 73.03] | 41205 | 533.3 | 12724 | 2.02 | 35.7 | 99.58% | 100.00% | 2 | 0 |
| N2 | **B1** | 173.90 | 207.31 | [197.60, 245.08] | 57174 | 544.1 | 12726 | 13.00 | 10.0 | 99.79% | 100.00% | 1 | 0 |
| N2 | **B2** | 171.03 | 229.04 | [200.05, 426.82] | 44079 | 549.4 | 12757 | 4.00 | 25.3 | 99.58% | 100.00% | 2 | 0 |
| N2 | **B3** | 170.33 | 227.00 | [196.20, 259.99] | 41242 | 542.5 | 12735 | 2.05 | 38.9 | 99.79% | 100.00% | 1 | 0 |
| N2 | **P** | 171.68 | 223.54 | [202.26, 254.02] | 41714 | 553.4 | 12709 | 2.38 | 35.7 | 99.79% | 100.00% | 1 | 0 |
| N2 | **P_ablation** | 172.63 | 284.82 | [237.08, 454.77] | 41715 | 540.5 | 12740 | 2.38 | 36.1 | 99.79% | 100.00% | 1 | 0 |
| N3 | **B1** | 359.40 | 858.57 | [797.61, 1383.47] | 57174 | 554.8 | 12716 | 13.00 | 10.0 | 98.75% | 100.00% | 6 | 0 |
| N3 | **B2** | 352.24 | 757.20 | [670.69, 802.10] | 44079 | 545.9 | 12725 | 4.00 | 25.5 | 99.79% | 100.00% | 1 | 0 |
| N3 | **B3** | 349.31 | 841.54 | [801.79, 1176.79] | 41242 | 538.9 | 12732 | 2.05 | 39.5 | 99.58% | 100.00% | 2 | 0 |
| N3 | **P** | 349.26 | 803.48 | [676.12, 871.59] | 41242 | 546.4 | 12715 | 2.05 | 38.0 | 99.58% | 100.00% | 2 | 0 |
| N3 | **P_ablation** | 352.33 | 928.64 | [839.62, 1370.35] | 42624 | 550.2 | 12714 | 3.00 | 36.0 | 99.58% | 100.00% | 2 | 0 |
| N4 | **B1** | 34.78 | 479.13 | [398.23, 768.15] | 57174 | 544.2 | 12716 | 13.00 | 10.0 | 99.38% | 100.00% | 3 | 0 |
| N4 | **B2** | 37.46 | 467.48 | [374.27, 665.41] | 44079 | 537.0 | 12744 | 4.00 | 25.3 | 99.79% | 100.00% | 1 | 0 |
| N4 | **B3** | 35.10 | 433.28 | [388.94, 505.79] | 41205 | 542.2 | 12748 | 2.02 | 38.5 | 99.58% | 100.00% | 2 | 0 |
| N4 | **P** | 32.40 | 725.78 | [414.87, 810.27] | 41205 | 531.9 | 12722 | 2.02 | 35.3 | 99.58% | 100.00% | 2 | 0 |
| N4 | **P_ablation** | 33.91 | 756.34 | [401.27, 838.72] | 41315 | 539.2 | 12720 | 2.10 | 35.7 | 99.17% | 100.00% | 4 | 0 |

## 2. Redesigned N4 Impaired-Window Analysis (Steps 7..11 Under Impaired N3)

Tests whether proactive refresh during favorable `N1` (Steps 0..6) avoids costly mandatory full handshakes during impaired `N3` (Steps 7..11):

| Policy | Impaired-Window Med TTFA (ms) | Impaired-Window p95 TTFA (ms) | p95 95% CI | Avg FULL Handshakes Inside Impaired N3 Window |
| :--- | ---: | ---: | :--- | ---: |
| **B1** | 356.95 | 863.64 | [517.16, 1396.12] | 5.00 |
| **B2** | 349.77 | 828.69 | [537.50, 1338.07] | 1.00 |
| **B3** | 351.59 | 839.91 | [511.91, 1375.37] | 1.02 |
| **P** | 347.65 | 964.76 | [793.06, 1364.36] | 0.05 |
| **P_ablation** | 351.85 | 886.22 | [777.71, 1189.78] | 1.02 |

## 3. Paired Seed-Block Bootstrap 95% Confidence Intervals for p95 Differences (V2-07)

If the 95% CI includes `0`, the observed p95 difference is **descriptive only (not statistically established at α = 0.05)**.

| Scope | Comparison | Observed p95 Δ (ms) | Paired 95% Bootstrap CI (ms) | Statistical Status |
| :--- | :--- | ---: | :--- | :--- |
| Combined `N1` | `P − B2` | +2.51 | [-18.24, +15.60] | Spans 0 (Descriptive only) |
| Combined `N1` | `P − B3` | +5.63 | [-6.37, +20.14] | Spans 0 (Descriptive only) |
| Combined `N1` | `P − P_ablation` | +4.01 | [-14.81, +17.70] | Spans 0 (Descriptive only) |
| Combined `N2` | `P − B2` | -5.50 | [-181.53, +43.06] | Spans 0 (Descriptive only) |
| Combined `N2` | `P − B3` | -3.46 | [-50.24, +49.55] | Spans 0 (Descriptive only) |
| Combined `N2` | `P − P_ablation` | -61.28 | [-221.82, -8.99] | Excludes 0 (Significant) |
| Combined `N3` | `P − B2` | +46.28 | [-73.77, +159.10] | Spans 0 (Descriptive only) |
| Combined `N3` | `P − B3` | -38.06 | [-373.02, +37.41] | Spans 0 (Descriptive only) |
| Combined `N3` | `P − P_ablation` | -125.16 | [-600.61, -16.38] | Excludes 0 (Significant) |
| Combined `N4` | `P − B2` | +258.30 | [-103.53, +409.22] | Spans 0 (Descriptive only) |
| Combined `N4` | `P − B3` | +292.50 | [-21.96, +399.87] | Spans 0 (Descriptive only) |
| Combined `N4` | `P − P_ablation` | -30.56 | [-356.25, +331.80] | Spans 0 (Descriptive only) |
| `N4` Impaired (Steps 7–11) | `P − B2` | +136.07 | [-142.13, +685.08] | Spans 0 (Descriptive only) |
| `N4` Impaired (Steps 7–11) | `P − B3` | +124.85 | [-570.54, +571.25] | Spans 0 (Descriptive only) |
| `N4` Impaired (Steps 7–11) | `P − P_ablation` | +78.55 | [-361.69, +544.56] | Spans 0 (Descriptive only) |
| Stratified `W1` `N4` | `P − B2` | +328.43 | [-108.42, +893.06] | Spans 0 (Descriptive only) |
| Stratified `W1` `N4` | `P − B3` | +348.88 | [-303.98, +909.11] | Spans 0 (Descriptive only) |
| Stratified `W2` `N4` | `P − B2` | +79.69 | [-365.65, +400.61] | Spans 0 (Descriptive only) |
| Stratified `W2` `N4` | `P − B3` | +158.44 | [-24.14, +369.47] | Spans 0 (Descriptive only) |
