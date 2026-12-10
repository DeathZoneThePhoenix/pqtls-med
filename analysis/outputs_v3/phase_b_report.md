# Phase B v3 (O2 / RQ2) Context-Factor Sensitivity & Cost Model Report — Deliverable D2

Analyzed **320** pilot connections from `results_v3\phase_b_pilot.csv` and frozen model `controller\frozen_model.json`.

## 1. One-Factor-at-a-Time (OFAT) & Pilot Sensitivity Table

| Study Part | Factor | Level | Med Full TTFA (ms) | Med Resumed TTFA (ms) | Full − Resumed Δ (ms) |
| :--- | :--- | :--- | ---: | ---: | ---: |
| ofat | `bandwidth` | `1mbps` | 60.27 | 49.78 | +10.49 |
| ofat | `bandwidth` | `20mbps` | 26.44 | 25.20 | +1.24 |
| ofat | `cpu_quota` | `0.5_cpu` | 22.19 | 21.22 | +0.97 |
| ofat | `cpu_quota` | `1.0_cpu` | 21.66 | 20.32 | +1.34 |
| ofat | `interval` | `15s` | 24.61 | 20.17 | +4.43 |
| ofat | `interval` | `5s` | 24.37 | 20.26 | +4.11 |
| ofat | `loss` | `0pct` | 24.52 | 20.51 | +4.01 |
| ofat | `loss` | `3pct` | 34.87 | 23.73 | +11.13 |
| ofat | `rtt` | `100ms` | 337.15 | 324.88 | +12.28 |
| ofat | `rtt` | `5ms` | 23.21 | 20.55 | +2.66 |
| pilot_grid | `grid_W1` | `N1` | 26.48 | 23.08 | +3.40 |
| pilot_grid | `grid_W1` | `N2` | 175.62 | 168.77 | +6.85 |
| pilot_grid | `grid_W1` | `N3` | 350.68 | 350.57 | +0.10 |
| pilot_grid | `grid_W2` | `N1` | 28.69 | 21.04 | +7.65 |
| pilot_grid | `grid_W2` | `N2` | 178.35 | 177.87 | +0.48 |
| pilot_grid | `grid_W2` | `N3` | 368.08 | 380.41 | -12.33 |

## 2. Frozen Linear Cost Model (`controller/frozen_model.json`)

- **Goodness of Fit**: $R^2_{\text{full}} = 0.99964$, $R^2_{\text{resume}} = 0.99943$
- **Freshness Penalty ($\lambda$)**: `12.336 ms`
- **Informative Context Inputs**: `rtt_ms, loss_pct, inv_bw_mbps, workload_profile`
- **Uninformative Cost Inputs (reported transparently)**: `reconnection_interval_G_sec`

| Feature | $\beta_{\text{full}}$ | $\beta_{\text{resume}}$ | $\Delta \beta$ (Full − Resume) |
| :--- | ---: | ---: | ---: |
| `intercept` | 2.2443 | 1.3794 | +0.8649 |
| `rtt_ms` | 1.0733 | 1.0351 | +0.0382 |
| `loss_pct` | -0.4728 | 0.0345 | -0.5072 |
| `inv_bw_mbps` | 28.4596 | 21.6300 | +6.8296 |
| `is_W2` | 0.6282 | 0.8759 | -0.2477 |
