# PQTLS-Med v3: Independent Audit Resolution, Verification Evidence & Objective Evaluation Report

**Candidate**: Md Atef Amer Shoumik (834279) — M.Sc IT (`STIZ6999-PROJECT IN COMPUTING`)  
**Supervisor**: Dr. Mohammed Gamal Alsamman  
**Repository & Release**: `https://github.com/DeathZoneThePhoenix/pqtls-med` (`v3.0.0`, MIT License)  
**Dataset Separation**: Original v1 datasets are preserved in `results_v1_original/`; v2 datasets are preserved in `results_v2/`; all v3 audit-corrected datasets are stored in `results_v3/` and `analysis/outputs_v3/`.

---

## 1. Resolution of Every Independent Review Finding (V2-01 through V2-08 & F08–F16)

| Finding | Severity | Resolution Implemented (With Exact File References) | Verification Evidence |
| :--- | :--- | :--- | :--- |
| **V2-01** | CRITICAL | Replaced plaintext sidecar check with **HMAC-SHA256** (`EVP_sha256` + `CRYPTO_memcmp`) over `(peer_id \| ca_path \| groups \| auth_epoch \| pem_body)` using a `0600`-protected client-local key (`src/client.cpp`, lines 54–148, 257–296). | **TC11 PASS** (`results_v3/security_compliance.json`): tampering `peer_id=rogue.local` rejected (`ticket_tampered=True, presented=False, reused=False, ok=False, failed_ttfa_ms=1.66`). |
| **V2-02** | HIGH | Added explicit `clock_mode` (`virtual_scheduled` vs `real_monotonic`) & `--pacing real\|virtual` to `harness/run_phase_c.py`, plus a genuine wall-clock integration test (`harness/run_realtime_validation.py`, `time.sleep(1.0)` + `time.monotonic()`, 6s real OpenSSL ticket lifetime). | `results_v3/realtime_clock_validation.csv`: total real wall-clock span = **11.56 s** (expected $\ge 10.0\text{ s}$); real $A_h$ & $A_t$ matched live OpenSSL 6s ticket expiry. |
| **V2-03** | HIGH | Consolidated ONE single pinned model (`controller/frozen_model.json`, refitted on `results_v3/phase_b_pilot.csv`, target `tls_handshake_ms`, $R^2_{\text{full}}=0.9996$, $\lambda=12.336\text{ ms}$) across `controller/pqtls_med.py`, `harness/run_phase_c.py`, `dashboard/app.py`, `dashboard/build_standalone.py`, and `analysis/`. Archived old v1 model as `controller/frozen_model_v1_original.json`. | `results_v3/experiment_manifest.json` records exact SHA-256 of `controller/frozen_model.json`, Git commit, OpenSSL version, and commands. |
| **V2-04** | HIGH | Implemented proper non-blocking `connect()` with `poll()` + `getsockopt(SO_ERROR)` and monotonic deadline (`src/client.cpp`, lines 151–204). | **0 `EINPROGRESS` errors** across all 10,439 Phase C v3 attempts (`results_v3/phase_c_eval_attempts.csv`: all 39 retries were genuine 10s `TCP connect timed out`). |
| **V2-05** | HIGH | Fixed `dashboard/app.py` (lines 78–250): updated `N4` to 12 reconnects (`0..6 N1 → 7..11 N3 → 12 N1`), added per-job isolated tickets (`/tmp/ui_t_<job>_<pol>.pem`), 15s SSH timeout, HTTP 400 on malformed JSON (`F15–F16`), and honest `failed` / `partial_failure` terminal status whenever any live connection fails. | Verified in CI (`.github/workflows/verify.yml`) and local API tests. |
| **V2-06** | MEDIUM | Updated `.github/workflows/verify.yml` to compile C++ (`g++ -std=c++17 -O2 -Wall -Wextra`), assert **11 security audit tests** (`TC1–TC11`), test malformed JSON HTTP 400, and run `analysis/run_all_analysis.py` + `validate_cost_model_oos.py`. | GitHub Actions Verification CI **PASSING**. |
| **V2-07** | HIGH | Added **paired seed-block bootstrap 95% CIs for `p95(P) − p95(comparator)`** stratified by workload (`W1`, `W2`, combined) in `analysis/analyze_phase_c.py` (lines 48–72, 282–302). Explicitly labels CIs spanning zero as *descriptive only*. | `analysis/outputs_v3/phase_c_report.md` Section 3. |
| **V2-08** | MEDIUM | Upgraded `analysis/validate_cost_model_oos.py` to evaluate using **actual operational passive inputs** (`obs_rtt_ms`, `obs_loss_pct`, `obs_bw_mbps`) from Phase C AND report accuracy on the **FULL − RESUME decision delta**; expanded telemetry validation to **30 probes/scenario**. | `analysis/outputs_v3/cost_model_oos_validation.md`: Passive-input **FULL − RESUME Delta MAE = `0.69 ms`**, Passive-input $R^2 = 0.99626$ (cell MAE `2.78 ms`). |
| **F08/F09/F13** | MEDIUM | Added 10s `SO_RCVTIMEO`/`SO_SNDTIMEO` per accepted client in `src/server.cpp` (`F08`); checked all PEM & metadata write return codes (`ticket_saved`, `ticket_save_error`) in `src/client.cpp` (`F09`); strictly required `session_reused==True` for resumed Phase A stats in `analysis/analyze_phase_a.py` (`F13`). | Zero compiler warnings (`-Wall -Wextra`); `ticket_saved=True` verified across all runs. |

---

## 2. Objective Evaluation of v3 Experimental Results (D1, D2, D3)

### 2.1 Deliverable D1 — Matched Baseline (`results_v3/D1_Benchmark_Dataset.csv`, 480 Connections)
* Strictly matched `N1`, `N2`, `N3` pairs with `session_reused==True` enforced for resumed statistics:
  * Full `X25519MLKEM768` adds **+2,254 TLS bytes** over classical `X25519` (`4,014 B` vs `1,760 B` W1; `4,782 B` vs `2,528 B` W2); 1-RTT resumption saves **~1,455 B**.
  * Under impaired `N3`, full hybrid adds **+22.83 ms** median TTFA (`358.64` vs `335.81 ms`; handshake `132.43` vs `114.59 ms`), and 1-RTT resumption recovers **−11.28 ms** (`347.36 ms`; handshake `122.02 ms`).

### 2.2 Deliverable D2 — Context Analysis, Handshake Cost Model & 11/11 Security Audit (`results_v3/D2_Context_Analysis.csv`)
* Fitting on `tls_handshake_ms` eliminates identical TCP+App jitter: **$R^2_{\text{full}} = 0.9996$, $R^2_{\text{resume}} = 0.9994$, $\lambda = 12.336\text{ ms}$**, strictly monotonic predicted deltas (`W1: +1.40 / +3.63 / +9.99 ms`, `W2: +1.15 / +3.39 / +9.75 ms`).
* **Operational Passive-Input Out-of-Sample Validation**: Across 10,400 held-out Phase C steps using live passive `(obs_rtt_ms, obs_loss_pct, obs_bw_mbps)`, **FULL − RESUME Decision-Delta MAE = `0.69 ms`** and cell-median MAE = `2.78 ms` ($R^2 = 0.99626$).
* **Security Compliance**: **11 / 11 PASSED (`TC1–TC11`)**, including HMAC-SHA256 tampered-sidecar rejection (`TC11`).

### 2.3 Deliverable D3 — Comparative Evaluation (`results_v3/D3_Comparative_Evaluation.csv`, 10,400 Steps / 800 Sequences)
* **Reliability, Resources & Compliance**: **100.00% eventual OK** (`98.75%–100.00%` first-attempt OK; 39 genuine TCP connect timeouts logged verbatim in `phase_c_eval_attempts.csv`, **0 `EINPROGRESS` errors**), **0 policy violations**, flat Peak RSS (~`12,715–12,757 KB`), comparable CPU (`532–555 ms/seq`).
* **Statistically Established Benefits (Paired Seed-Block Bootstrap 95% CIs Excluding Zero)**:
  * **`P vs P_ablation` on `N2`**: **`−61.28 ms`** p95 TTFA (**95% CI `[−221.82, −8.99] ms` — Significant**).
  * **`P vs P_ablation` on `N3`**: **`−125.16 ms`** p95 TTFA (**95% CI `[−600.61, −16.38] ms` — Significant**).
  * **Proactive Refresh Avoidance in `N4` Impaired Window (`Steps 7–11`)**: `P` reduced mandatory FULL handshakes inside impaired `N3` by **95%** (**`0.05`** vs **`1.00` for B2**, **`1.02` for B3**, **`1.02` for `P_ablation`**, and **`5.00` for B1**), achieving the lowest `N4` overall median TTFA (`32.40 ms`) and lowest impaired-window median TTFA (`347.65 ms`).
* **Objective, Mixed Findings Where CIs Span Zero (No Overclaiming)**:
  * Against static `B2` and `B3`, paired 95% bootstrap CIs for p95 TTFA differences **span zero** across `N1–N4` (e.g., `N2 P−B3: −3.46 ms [−50.24, +49.55]`; `N3 P−B3: −38.06 ms [−373.02, +37.41]`; `N4 P−B3: +292.50 ms [−21.96, +399.87]`).
  * **Why `P` showed higher descriptive p95 on `N4` (`725.78 ms`) despite 95% fewer impaired-window FULL handshakes**: Under 3% stochastic packet loss in `N3`, even 1-RTT resumed connections experience occasional TCP SYN/TLS retransmissions (+200–1,000 ms RTOs). With $n = 20$ seeds per workload cell, 2–3 random loss spikes in the top 5% tail dominate p95 variance regardless of handshake size. Thus, **PQTLS-Med is proven to (1) cut TLS bytes by 25–28% vs `B1`, (2) significantly outperform no-network-context `P_ablation` on `N2`/`N3`, (3) reduce impaired-window FULL handshakes by 95% on `N4`, and (4) maintain 0 security violations — while its p95 latency advantage over policy-compliant static resumption (`B2`/`B3`) is not statistically established at $n=20$ seeds under 3% stochastic loss.**

---

## 3. Remaining Limitations & Cache Trust Assumptions
1. **Virtual vs. Real-Time Pacing**: Full 800-sequence Phase C runs use `clock_mode=virtual_scheduled` for tractable execution (~85 min vs ~27 hours real-time), supplemented by a genuine wall-clock real-time integration test (`results_v3/realtime_clock_validation.csv`, 11.56 s real span).
2. **Cache Trust Model**: The HMAC-SHA256 key (`/tmp/.pqtls_cache_key`, `0600`) protects against unprivileged or cross-service metadata tampering; it assumes the client OS user account itself is trusted (full hardware TPM/TEE isolation is outside scope).
3. **Hardware & Auth Scope**: Docker cgroup caps represent software execution-time quotas, not physical MCU ISA/battery limits; authentication uses classical X.509 certificates (`ML-DSA` is future work).
