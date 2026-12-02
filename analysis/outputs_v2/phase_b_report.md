# Phase B (O2 / RQ2) Context-Factor Sensitivity & Cost Model Report — Deliverable D2

Analyzed **320** pilot connections from `results/phase_b_pilot.csv` and frozen model `controller/frozen_model.json`.

## 1. One-Factor-at-a-Time (OFAT) & Pilot Sensitivity Table

| Study Part | Factor | Level | Med Full TTFA (ms) | Med Resumed TTFA (ms) | Full − Resumed Δ (ms) |
| :--- | :--- | :--- | ---: | ---: | ---: |
| ofat | `bandwidth` | `1mbps` | 57.53 | 55.76 | +1.77 |
| ofat | `bandwidth` | `20mbps` | 26.71 | 21.79 | +4.91 |
| ofat | `cpu_quota` | `0.5_cpu` | 29.02 | 21.16 | +7.85 |
| ofat | `cpu_quota` | `1.0_cpu` | 24.63 | 23.05 | +1.58 |
| ofat | `interval` | `15s` | 23.08 | 22.36 | +0.72 |
| ofat | `interval` | `5s` | 28.00 | 22.65 | +5.35 |
| ofat | `loss` | `0pct` | 23.58 | 21.32 | +2.26 |
| ofat | `loss` | `3pct` | 26.03 | 30.10 | -4.07 |
| ofat | `rtt` | `100ms` | 321.56 | 318.66 | +2.90 |
| ofat | `rtt` | `5ms` | 25.96 | 22.94 | +3.03 |
| pilot_grid | `grid_W1` | `N1` | 23.62 | 24.61 | -0.99 |
| pilot_grid | `grid_W1` | `N2` | 170.98 | 167.21 | +3.77 |
| pilot_grid | `grid_W1` | `N3` | 357.84 | 341.25 | +16.59 |
| pilot_grid | `grid_W2` | `N1` | 25.23 | 30.02 | -4.78 |
| pilot_grid | `grid_W2` | `N2` | 172.92 | 167.58 | +5.34 |
| pilot_grid | `grid_W2` | `N3` | 355.30 | 346.57 | +8.72 |

## 2. Frozen Linear Cost Model (`controller/frozen_model.json`)

- **Goodness of Fit**: $R^2_{\text{full}} = 0.99983$, $R^2_{\text{resume}} = 0.99953$
- **Freshness Penalty ($\lambda$)**: `13.049 ms`
- **Informative Context Inputs**: `rtt_ms, loss_pct, inv_bw_mbps, workload_profile`
- **Uninformative Cost Inputs (reported transparently)**: `reconnection_interval_G_sec`

| Feature | $\beta_{\text{full}}$ | $\beta_{\text{resume}}$ | $\Delta \beta$ (Full − Resume) |
| :--- | ---: | ---: | ---: |
| `intercept` | 8.1295 | 6.9433 | +1.1862 |
| `rtt_ms` | 3.1257 | 3.0607 | +0.0650 |
| `loss_pct` | 0.4384 | 0.7625 | -0.3242 |
| `inv_bw_mbps` | 34.4168 | 29.5286 | +4.8882 |
| `is_W2` | -0.2594 | 2.0596 | -2.3190 |
