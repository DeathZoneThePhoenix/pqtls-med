# Phase B (O2 / RQ2) Context-Factor Sensitivity & Cost Model Report — Deliverable D2

Analyzed **320** pilot connections from `results/phase_b_pilot.csv` and frozen model `controller/frozen_model.json`.

## 1. One-Factor-at-a-Time (OFAT) & Pilot Sensitivity Table

| Study Part | Factor | Level | Med Full TTFA (ms) | Med Resumed TTFA (ms) | Full − Resumed Δ (ms) |
| :--- | :--- | :--- | ---: | ---: | ---: |
| ofat | `bandwidth` | `1mbps` | 65.54 | 59.61 | +5.93 |
| ofat | `bandwidth` | `20mbps` | 23.61 | 24.60 | -0.99 |
| ofat | `cpu_quota` | `0.5_cpu` | 22.61 | 22.94 | -0.33 |
| ofat | `cpu_quota` | `1.0_cpu` | 24.06 | 21.12 | +2.94 |
| ofat | `interval` | `15s` | 23.19 | 21.11 | +2.08 |
| ofat | `interval` | `5s` | 24.14 | 20.51 | +3.63 |
| ofat | `loss` | `0pct` | 22.80 | 25.49 | -2.70 |
| ofat | `loss` | `3pct` | 34.04 | 25.41 | +8.63 |
| ofat | `rtt` | `100ms` | 315.88 | 315.51 | +0.37 |
| ofat | `rtt` | `5ms` | 23.78 | 19.81 | +3.97 |
| pilot_grid | `grid_W1` | `N1` | 22.97 | 20.79 | +2.18 |
| pilot_grid | `grid_W1` | `N2` | 169.18 | 172.06 | -2.88 |
| pilot_grid | `grid_W1` | `N3` | 352.16 | 335.08 | +17.08 |
| pilot_grid | `grid_W2` | `N1` | 22.69 | 22.21 | +0.48 |
| pilot_grid | `grid_W2` | `N2` | 187.91 | 170.27 | +17.64 |
| pilot_grid | `grid_W2` | `N3` | 385.42 | 365.24 | +20.18 |

## 2. Frozen Linear Cost Model (`controller/frozen_model.json`)

- **Goodness of Fit**: $R^2_{\text{full}} = 0.99805$, $R^2_{\text{resume}} = 0.9981$
- **Freshness Penalty ($\lambda$)**: `23.198 ms`
- **Informative Context Inputs**: `rtt_ms, loss_pct, inv_bw_mbps, workload_profile`
- **Uninformative Cost Inputs (reported transparently)**: `reconnection_interval_G_sec`

| Feature | $\beta_{\text{full}}$ | $\beta_{\text{resume}}$ | $\Delta \beta$ (Full − Resume) |
| :--- | ---: | ---: | ---: |
| `intercept` | 4.4293 | 4.7241 | -0.2948 |
| `rtt_ms` | 3.0832 | 3.0747 | +0.0085 |
| `loss_pct` | 3.4028 | 0.4153 | +2.9875 |
| `inv_bw_mbps` | 42.7908 | 36.3390 | +6.4518 |
| `is_W2` | 9.9531 | 4.7732 | +5.1798 |
