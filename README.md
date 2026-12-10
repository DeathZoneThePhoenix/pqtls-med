# PQTLS-Med

[![PQTLS-Med Verification CI](https://github.com/DeathZoneThePhoenix/pqtls-med/actions/workflows/verify.yml/badge.svg)](https://github.com/DeathZoneThePhoenix/pqtls-med/actions/workflows/verify.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

**Adaptive Session Management for Hybrid Post-Quantum TLS 1.3 (`X25519MLKEM768`) in Connected Medical Device Communications**  
M.Sc IT Research Project (`STIZ6999-PROJECT IN COMPUTING`) — Md Atef Amer Shoumik (834279), Universiti Utara Malaysia (UUM)  
Supervisor: Dr. Mohammed Gamal Alsamman  
Live Interactive Dashboard: **[https://deathzonethephoenix.github.io/pqtls-med-dashboard/](https://deathzonethephoenix.github.io/pqtls-med-dashboard/)**

---

## Scope & Container Cgroup Resource Quota Clarification
To ensure transparent scientific interpretation:
* **Software Execution-Time Quotas vs. Embedded Hardware Limits**: The Docker container resource limits used for synthetic profiles **W1** (`0.5 CPU`, `128 MB RAM`) and **W2** (`1.0 CPU`, `256 MB RAM`) are enforced via Linux **cgroup resource caps**, which represent **software execution-time quotas** rather than physical microcontroller hardware instruction set architecture (ISA) limitations, clock cycles, or direct battery/energy measurements.
* **Synthetic Emulation Scope**: All workloads (`256 B / 5 s` and `1,024 B / 15 s`) and link impairments (`tc/netem` scenarios `N1–N4`) are reproducible synthetic emulations over unmodified **OpenSSL 3.5 LTS** (TLS 1.3 only, 0-RTT disabled, classical X.509 certificate authentication). Findings do not establish clinical safety or regulatory compliance on certified medical hardware.

---

## Open-Access Reproducibility & Artifact Map
All OpenSSL testbed orchestration scripts, `tc/netem` network emulation configurations, raw datasets, and zero-dependency statistical analysis codes are published openly under the [MIT License](LICENSE):

| Deliverable | Research Scope | Orchestration & Config Artifacts | Raw Dataset | Statistical Analysis & Figures |
| :--- | :--- | :--- | :--- | :--- |
| **Testbed** | OpenSSL 3.5 + Docker + `tc/netem` | `docker/Dockerfile`, `src/client.cpp`, `src/server.cpp`, `harness/start_testbed.sh`, `harness/netem.sh` | `certs/` | — |
| **D1 (O1/RQ1)** | Classical vs Hybrid Full & Resumed Baseline (Matched N1–N3) | `harness/run_phase_a.py` | `results_v3/D1_Benchmark_Dataset.csv` (480 conns) | `analysis/analyze_phase_a.py` → `analysis/outputs_v3/phase_a_*`, `fig_rq1_*.svg` |
| **D2 (O2/RQ2)** | Context Sensitivity, Handshake Cost Model & 11/11 Security Audit | `harness/run_phase_b_pilot.py`, `controller/fit_cost_model.py`, `controller/security_gate.py`, `controller/pqtls_med.py`, `harness/test_security_rules.py` | `results_v3/D2_Context_Analysis.csv` (320 conns), `controller/frozen_model.json`, `results_v3/security_compliance.json` (11/11) | `analysis/analyze_phase_b.py`, `analysis/validate_cost_model_oos.py` → `analysis/outputs_v3/*` |
| **D3 (O3/RQ3)** | Comparative Policy Evaluation (`B1, B2, B3, P, P_ablation`, Redesigned N4) | `harness/run_phase_c.py`, `harness/run_realtime_validation.py` | `results_v3/D3_Comparative_Evaluation.csv` (800 seqs / 10,400 steps) + `phase_c_eval_attempts.csv` | `analysis/analyze_phase_c.py` → `analysis/outputs_v3/phase_c_*`, `fig_rq3_*.svg` |
| **Report & Manifest** | Audit Resolution, Paired CIs & SHA-256 Reproducibility | `harness/verify_testbed_and_telemetry.py` | `results_v3/experiment_manifest.json`, `results_v3/realtime_clock_validation.csv` | `TECHNICAL_REPORT_V3.md` (v1/v2 preserved separately in `results_v1_original/` & `results_v2/`) |
| **Dashboard** | Interactive Results & Synthetic Workload Explorer | `dashboard/app.py`, `dashboard/index.html`, `dashboard/build_standalone.py` | `docs/index.html` | Live at GitHub Pages |

---

## Cloud Demo (GitHub Codespaces — No Local Setup)
Click **Code → Codespaces → Create codespace on main** to launch a cloud Ubuntu environment with Docker and OpenSSL 3.5 pre-configured, then run:
```bash
sudo bash harness/start_testbed.sh
sudo python3 harness/test_security_rules.py
python3 dashboard/app.py
```

## Local Quick Start
```bash
# 1. Launch interactive Testbed Dashboard (zero dependencies, works offline)
python3 dashboard/app.py

# 2. Reproduce all RQ1 / RQ2 / RQ3 tables, sequence-block bootstrap CIs, and SVG figures
python3 analysis/run_all_analysis.py

# 3. Re-run live OpenSSL 3.5 Docker experiments (Linux / Ubuntu VM / Codespaces)
sudo bash harness/start_testbed.sh
sudo python3 harness/test_security_rules.py
sudo python3 harness/run_phase_c.py --seeds 1 --out results/phase_c_dryrun.csv
sudo python3 harness/run_phase_c.py --seeds 20 --out results/phase_c_eval.csv
```
