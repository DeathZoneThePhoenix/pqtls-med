# PQTLS-Med

[![PQTLS-Med Verification CI](https://github.com/DeathZoneThePhoenix/pqtls-med/actions/workflows/verify.yml/badge.svg)](https://github.com/DeathZoneThePhoenix/pqtls-med/actions/workflows/verify.yml)

**Adaptive Session Management for Hybrid Post-Quantum TLS 1.3 (`X25519MLKEM768`) in Connected Medical Device Communications**  
M.Sc IT Research Project (`STIZ6999-PROJECT IN COMPUTING`) — Md Atef Amer Shoumik (834279)

## Cloud Demo (GitHub Codespaces — No Local Setup)
Click **Code → Codespaces → Create codespace on main** to launch a cloud Ubuntu environment with Docker and OpenSSL 3.5 pre-configured, then run:
```bash
sudo bash harness/start_testbed.sh
sudo python3 harness/test_security_rules.py
python3 dashboard/app.py
```

## Repository Layout
* `src/` — OpenSSL 3.5 LTS C++ TLS 1.3 client & server with monotonic timing and `TCP_INFO` instrumentation
* `docker/` — Reproducible Ubuntu 26.04 + OpenSSL 3.5 container image definition
* `certs/` — Local CA and server X.509 certificates for testbed authentication
* `controller/` — Mandatory security gate (`security_gate.py`), pilot regression fitter (`fit_cost_model.py`), frozen model (`frozen_model.json`), and adaptive controller (`pqtls_med.py`)
* `harness/` — `tc/netem` script (`netem.sh`), container launcher (`start_testbed.sh`), security audit (`test_security_rules.py`), and Phase A / B / C experiment harnesses
* `results/` — Collected CSV/JSON empirical datasets (D1, D2, security compliance, D3)
* `analysis/` — Zero-dependency statistical analysis and publication figure generators (RQ1, RQ2, RQ3)
* `dashboard/` — Zero-dependency interactive Web UI (`python dashboard/app.py` → `http://127.0.0.1:8080`)
* `docs/` — Standalone browser-ready interactive dashboard ([Live Demo](https://deathzonethephoenix.github.io/pqtls-med-dashboard/))

## Quick Start
```bash
# Launch interactive Testbed Dashboard (works offline on Windows/macOS/Linux)
python dashboard/app.py

# Or run full testbed experiments in Ubuntu VM / Docker:
sudo bash harness/start_testbed.sh
sudo python3 harness/run_phase_c.py --seeds 1 --out results/phase_c_dryrun.csv
sudo python3 harness/run_phase_c.py --seeds 20 --out results/phase_c_eval.csv
python3 analysis/run_all_analysis.py
```
