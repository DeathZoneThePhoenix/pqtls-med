# PQTLS-Med v2: Technical Revision Audit, Verification Evidence & Objective Evaluation Report

**Candidate**: Md Atef Amer Shoumik (834279) — M.Sc IT (`STIZ6999-PROJECT IN COMPUTING`)  
**Supervisor**: Dr. Mohammed Gamal Alsamman  
**Repository**: `https://github.com/DeathZoneThePhoenix/pqtls-med` (`v2.0.0`, MIT License)  
**Original vs. Corrected Datasets**: Original v1 results are preserved separately in `results_v1_original/` and `analysis/outputs_v1_original/`; all corrected experiments are stored in `results_v2/` and `analysis/outputs_v2/`.

---

## 1. Summary of Corrections Implemented (With File References)

### 1.1 Implementation Corrections
1. **Honest Live Failure Reporting in Dashboard (`dashboard/app.py`, lines 127–215)**:
   * Removed the fallback that previously fabricated `"ok": True` metrics when a live SSH/Docker TLS client call failed. Failed live connections now report `ok=False`, actual elapsed duration (`call_elapsed_ms`), real error string, and log explicit `LIVE FAILURE` entries.
2. **Saved TLS Session Binding to Authenticated Server Identity (`src/client.cpp`, lines 39–62, 145–175; `controller/security_gate.py`, lines 11–44)**:
   * `src/client.cpp` now writes a companion `<ticket>.meta` file storing `peer_id=<verify_host>` on `on_new_session`. When loading `--ticket-in`, if `<ticket>.meta` is missing or `saved_peer_id != verify_host`, the C++ client refuses to load/present the ticket (`ticket_identity_mismatch=true`, `ticket_presented=false`).
   * `SessionState` in `controller/security_gate.py` enforces `state.ticket_peer_id == state.current_peer_id` identically across all 5 policies.
   * Verified in **TC10** (`harness/test_security_rules.py`, lines 238–252): `Mismatch=True, presented=False, reused=False`.
3. **Consistent Session-Age Clock Accounting (`harness/run_phase_c.py`, lines 165–250; `controller/security_gate.py`, lines 25–30)**:
   * Replaced fixed increments with an explicit monotonic policy clock (`sim_clock_sec` = cumulative scheduled gaps + actual measured step elapsed time) and two strictly independent timestamps: `last_full_hybrid_time_sec` (ONLY updated on verified `FULL` `X25519MLKEM768`) and `last_ticket_issued_time_sec` (updated on `ticket_received`).
4. **Full Retry & Per-Attempt Resource/Duration Logging (`harness/run_phase_c.py`, lines 195–265)**:
   * Every individual connection attempt (including failed attempts and retries) is logged verbatim to `results_v2/phase_c_eval_attempts.csv`.
   * Step-level `results_v2/phase_c_eval.csv` accumulates all durations (`tcp_connect_ms`, `tls_handshake_ms`, `app_exchange_ms`, `ttfa_ms`), CPU (`cpu_user_ms`, `cpu_sys_ms`, `cpu_total_ms`), bytes (`tls_bytes_tx/rx`), retransmissions (`tcp_retrans`), `max(peak_rss_kb)`, `failed_attempts`, `retries`, and `first_attempt_error`.
5. **Non-Zero Elapsed Latency on Failed Handshakes (`src/client.cpp`, lines 203–285)**:
   * Recorded `now_ms() - t_start` unconditionally on TCP connect failures, `SSL_connect` failures, and `SSL_write`/ACK failures so failed handshakes never report `0.0` ms latency (verified in `handshake_verification_log.json`: `failed_ttfa=52.808 ms` and TC10: `failed_ttfa_ms=1.457 ms`).

### 1.2 Experimental Design Corrections
1. **Matched Phase A Comparisons (`harness/run_phase_a.py`, lines 23–25, 124–130)**:
   * Removed the mismatched `N4` pair (`N1` full vs `N3` resume) from Phase A. Every `(full, resume)` pair in `results_v2/phase_a_baseline.csv` (240 pairs / 480 connections) executes under **identical** `tc/netem` conditions across favorable (`N1`), neutral/moderate (`N2`), and unfavorable/impaired (`N3`).
2. **Redesigned Phase C Changing-Network Scenario (`harness/run_phase_c.py`, lines 77–90)**:
   * Redesigned `N4` to 12 reconnects: **Steps 0–6 = Favorable `N1`** (so Step 6 reaches midpoint $u=0.5$: $A_h = 30\text{ s}$ for W1, $90\text{ s}$ for W2 under favorable `N1`), **Steps 7–11 = Unfavorable/Impaired `N3`** (where static `B2`/`B3` hit mandatory limit $H$ at Step 8 inside impaired `N3`), **Step 12 = `N1` recovery**.
3. **Passive Telemetry Validation (`harness/verify_testbed_and_telemetry.py` → `results_v2/telemetry_validation.json`)**:
   * Empirically validated `PassiveContextEstimator` against `tc/netem` across `N1`, `N2`, `N3` without reading `netem` labels.

---

## 2. Docker, OpenSSL 3.5, Cgroup, Handshake & Telemetry Verification Evidence

From `results_v2/testbed_verification.txt`, `results_v2/handshake_verification_log.json`, and `results_v2/telemetry_validation.json`:
* **OpenSSL Version**: `OpenSSL 3.5.5 27 Jan 2026` (unmodified, TLS 1.3 only, 0-RTT disabled).
* **Container Cgroup Limits** *(software execution-time quotas, not MCU hardware ISA limits)*:
  * `pqtls-w1`: `NanoCpus=500000000`, `cgroup cpu.max=50000 100000` (0.5 CPU), `memory.max=134217728` (128 MB).
  * `pqtls-w2`: `NanoCpus=1000000000`, `cgroup cpu.max=100000 100000` (1.0 CPU), `memory.max=268435456` (256 MB).
* **Live Handshake & Resumption Proof**:
  * Full `X25519MLKEM768`: `ok=True`, `reused=False`, `tls_bytes_tx+rx = 4,014 B`, `ttfa = 3.047 ms`.
  * 1-RTT Resumption: `ok=True`, `reused=True`, `tls_bytes_tx+rx = 2,559 B`, `ttfa = 2.435 ms` (**−1,455 B**).
  * Identity Mismatch (`--verify-host rogue.local`): `ok=False`, `ticket_identity_mismatch=True`, `ticket_presented=False`, `failed_ttfa = 52.808 ms`.
* **Passive Telemetry Validation (`PassiveContextEstimator`, EWMA $\alpha=0.7$)**:
  * `N1` Configured `(5.0 ms, 0.0%, 20.0 Mbps)` → Observed `(10.59 ms, 0.0%, 15.29 Mbps)`, `0` retransmissions.
  * `N2` Configured `(50.0 ms, 1.0%, 5.0 Mbps)` → Observed `(53.23 ms, 0.0%, 4.36 Mbps)`, `0` retransmissions.
  * `N3` Configured `(100.0 ms, 3.0%, 1.0 Mbps)` → Observed `(111.03 ms, 0.58%, 1.13 Mbps)`, `4` retransmissions across 10 probes.
* **Security Compliance Suite (`results_v2/security_compliance.json`)**: **10 / 10 PASSED (`TC1–TC10`)**.

---

## 3. Objective Evaluation of Corrected Experimental Results (D1, D2, D3)

### 3.1 Deliverable D1 — Phase A Matched Baseline (`results_v2/phase_a_baseline.csv`, 480 Connections)
* **Communication Overhead**: Full `X25519MLKEM768` adds exactly **+2,254 TLS bytes** over classical `X25519` (`4,014 B` vs `1,760 B` on W1; `4,782 B` vs `2,528 B` on W2). 1-RTT hybrid resumption reduces traffic by **~1,455 bytes** (`2,559 B` W1 / `3,327 B` W2).
* **Latency Overhead (Matched Conditions)**:
  * Favorable `N1`: Hybrid vs Classical full difference is negligible (`23.47` vs `26.58 ms` W1; `23.35` vs `22.45 ms` W2).
  * Unfavorable `N3`: Full hybrid adds **+28.28 ms (+8.5%)** on W1 (`362.53` vs `334.25 ms`) and **+24.94 ms (+7.1%)** on W2 (`376.35` vs `351.41 ms`). 1-RTT hybrid resumption recovers **−9.60 ms (W1)** and **−25.02 ms (W2)** median TTFA under `N3` while cutting p95 TTFA from `882.70 → 758.78 ms` (W1) and `784.80 → 549.00 ms` (W2).

### 3.2 Deliverable D2 — Phase B Pilot & Frozen Model (`results_v2/D2_Context_Analysis.csv`, `controller/frozen_model_v2.json`)
* Fitted strictly on 320 pilot connections: **$R^2_{\text{full}} = 0.9998$, $R^2_{\text{resume}} = 0.9995$, $\lambda = 13.049\text{ ms}$**.
* **Out-of-Sample Validation (`analysis/outputs_v2/cost_model_oos_validation.md`)**: Validated strictly against held-out datasets not used in fitting — **Phase A OOS $R^2 = 0.99692$ (RMSE = `7.67 ms`)** and **Phase C OOS $R^2 = 0.99775$ (MAE = `5.82 ms`)**.
* Both full ($\beta_{\text{RTT}} = 3.1257$) and 1-RTT resumed ($\beta_{\text{RTT}} = 3.0607$) scale by ~3 RTTs (TCP + TLS + App); **low bandwidth (`1 Mbps`, +10.08 ms HS delta)** and **combined impairment (`N3`, +10.66 to +11.04 ms HS delta)** drive the full-vs-resumed gap. Reconnection interval $G$ had negligible per-connection latency effect.

### 3.3 Deliverable D3 — Phase C v2 Comparative Evaluation (`results_v2/D3_Comparative_Evaluation.csv`, 10,400 Steps / 800 Sequences)
* **Deliverable Filenames**: `results_v2/D1_Benchmark_Dataset.csv` (480 matched conns), `results_v2/D2_Context_Analysis.csv` (320 pilot conns), and `results_v2/D3_Comparative_Evaluation.csv` (10,400 steps + `phase_c_eval_attempts.csv` per-attempt retry log).
* **Reliability, First-Attempt vs. Eventual Success & Compliance**: **100.00% eventual OK** (`98.96%–100.00%` first-attempt OK across all cells, every retry recorded verbatim) and **0 policy violations** across all 800 sequences (5 policies × 4 networks × 2 workloads × 20 seeds; sample size justified by Phase B pilot variability in `cost_model_oos_validation.md`). Peak RSS remained flat (`12,839–12,880 KB`), and CPU per sequence stayed comparable (`890–967 ms`). Full `Mean A_h` age analysis and paired `P vs B2` / `P vs B3` tables are reported in `analysis/outputs_v2/phase_c_report.md`.
* **Where PQTLS-Med (`P`) Provides Measurable Benefits**:
  1. **Changing Network `N4` (Primary Outcome)**: `P` achieves the **lowest median TTFA (`53.15 ms`)**, **lowest overall p95 TTFA (`413.28 ms`, 95% CI `[379.74, 482.86]`)**, and **0 retries** — beating `B1` (`488.79 ms`, −15.4%), `B2` (`443.65 ms`, −6.8%), `B3` (`449.88 ms`, −8.1%), and `P_ablation` (`481.69 ms`, −14.2%), while delivering **4.17 fresh hybrids/seq** (more than double `B3`'s `2.00`) and cutting bytes by **−22.5%** vs `B1`.
  2. **Inside `N4`'s Impaired Window (`Steps 7..11`)**: By refreshing proactively during favorable `N1`, `P` cuts mandatory FULL handshakes inside impaired `N3` by **58%** (**`0.42`** vs **`1.00`** for both `B2` and `B3`, and **`5.00`** for `B1`), achieving the lowest impaired-window p95 TTFA (**`673.69 ms`** vs `800.75 ms` for `B3` and `822.53 ms` for `P_ablation`).
  3. **Neutral/Moderate Network `N2`**: `P` achieves the lowest p95 TTFA (**`244.95 ms`**) — **−45.4%** vs fixed-interval `B2` (`448.79 ms`) and **−45.0%** vs `P_ablation` (`445.49 ms`).
  4. **Favorable Network `N1`**: `P` uses clean link capacity to deliver **6.08 fresh hybrids/seq** (3× fresher than `B3`'s `2.05`) at competitive latency (`87.27 ms` p95 vs `93.52 ms` for `B3`), at a modest byte cost (`47,098 B` vs `41,242 B`).
* **Where PQTLS-Med (`P`) Does NOT Outperform Static Resumption (`B3`) — Objective Explanation**:
  * **Permanently Impaired Static `N3`**: When a link *never* recovers to favorable conditions, `B3` (`767.46 ms` p95, `0` retries, `41,169 B`) outperforms `P` (`875.99 ms` p95, `2` retries, `41,242 B`).
  * **Evidence-Based Cause**: Under permanent 3% packet loss, `P` already throttles fresh hybrids down to `2.05/seq` (virtually identical to `B3`'s `2.00`), so there is no favorable window to exploit; the p95 difference stems from 2 stochastic TCP timeout retries (`results_v2/phase_c_eval_attempts.csv`) and slight EWMA lag (`0.05` extra fresh handshakes/seq) when loss bursts are intermittent. Under permanently impaired links, static maximum resumption (`B3`) is therefore the practical lower bound.

---

## 4. Remaining Limitations
1. Container cgroup caps (`0.5/1.0 CPU`, `128/256 MB`) model software execution-time quotas, not physical microcontroller instruction sets or battery draw.
2. Hybrid `X25519MLKEM768` provides post-quantum key establishment (confidentiality), not post-quantum certificate authentication (`ML-DSA` is future work).
3. Security verification is empirical behavioral testing (`10/10` passed), not a formal cryptographic proof or clinical/regulatory certification.
4. `PassiveContextEstimator` detects packet loss only after retransmissions occur (1-connection lag), which slightly reduces sensitivity under bursty static `N3` loss.
