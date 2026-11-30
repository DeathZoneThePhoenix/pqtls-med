#!/usr/bin/env python3
"""
PQTLS-Med Adaptive Session-Management Controller + Matched Static Baselines
Policies:
  B1         : Always full X25519MLKEM768 handshake
  B2         : Fixed-interval refresh at soft threshold S
  B3         : Maximum eligible resumption until hard limit H
  P          : Adaptive PQTLS-Med using live passively observed (R, L, B)
  P_ablation : Identical scoring formula with fixed pilot-average (R, L, B)
"""

import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Tuple

from security_gate import SessionState, evaluate_security_gate

FROZEN_MODEL_PATH = Path("controller/frozen_model.json")


@dataclass
class DecisionResult:
    action: str               # "FULL" or "RESUME"
    reason: str
    score_full: float
    score_resume: float
    obs_rtt_ms: float
    obs_loss_pct: float
    obs_bw_mbps: float
    decision_time_ms: float


class PassiveContextEstimator:
    """
    Estimates network context (R, L, B) purely from client-side measurements
    of completed connections (TCP_INFO RTT/retrans + excess handshake time).
    Never reads tc/netem configuration labels.
    """

    def __init__(self, alpha: float = 0.7):
        self.alpha = alpha
        self.initialized = False
        self.rtt_ms = 20.0
        self.loss_pct = 0.0
        self.bw_mbps = 10.0

    def update(self, metrics: Dict) -> None:
        ok = bool(metrics.get("ok", False))
        rtt_us = float(metrics.get("tcp_rtt_us", 0.0))
        retrans = int(metrics.get("tcp_retrans", 0))
        hs_ms = float(metrics.get("tls_handshake_ms", 0.0))
        total_bytes = float(metrics.get("tls_bytes_tx", 0)) + float(metrics.get("tls_bytes_rx", 0))

        # 1) Observed RTT from Linux kernel TCP_INFO
        sample_rtt = (rtt_us / 1000.0) if rtt_us > 0 else self.rtt_ms

        # 2) Observed loss proxy from TCP retransmissions / connection failures
        if not ok:
            sample_loss = 3.0
        elif retrans > 0:
            sample_loss = min(5.0, 1.5 * retrans)
        else:
            sample_loss = 0.0

        # 3) Passive bandwidth estimate from excess handshake time beyond 1 RTT + ~2ms crypto
        if ok and hs_ms > 0 and total_bytes > 0:
            excess_ms = max(0.8, hs_ms - sample_rtt - 2.0)
            est_bw = (total_bytes * 8.0) / (excess_ms * 1000.0)  # bits / ms -> kbps -> Mbps
            sample_bw = max(0.5, min(25.0, est_bw))
        else:
            sample_bw = 1.0

        if not self.initialized:
            self.rtt_ms = sample_rtt
            self.loss_pct = sample_loss
            self.bw_mbps = sample_bw
            self.initialized = True
        else:
            a = self.alpha
            self.rtt_ms = a * sample_rtt + (1.0 - a) * self.rtt_ms
            self.loss_pct = a * sample_loss + (1.0 - a) * self.loss_pct
            self.bw_mbps = a * sample_bw + (1.0 - a) * self.bw_mbps


class PQTLSMedController:
    def __init__(self, workload: str, policy: str, model_path: Path = FROZEN_MODEL_PATH):
        self.workload = workload
        self.policy = policy
        self.model = json.loads(Path(model_path).read_text())

        thr = self.model["policy_thresholds"][workload]
        self.soft_s = float(thr["soft_S_sec"])
        self.hard_h = float(thr["hard_H_sec"])
        self.lam = float(self.model["lambda_ms"])
        self.beta_full = self.model["beta_full"]
        self.beta_resume = self.model["beta_resume"]
        self.ablation_ctx = self.model["ablation_fixed_context"]
        self.ctx = PassiveContextEstimator(alpha=0.7)

    def _predict_costs(self, rtt_ms: float, loss_pct: float, bw_mbps: float) -> Tuple[float, float]:
        x = [
            1.0,
            float(rtt_ms),
            float(loss_pct),
            1.0 / max(float(bw_mbps), 0.25),
            1.0 if self.workload == "W2" else 0.0,
        ]
        t_full = sum(b * xi for b, xi in zip(self.beta_full, x))
        t_res = sum(b * xi for b, xi in zip(self.beta_resume, x))
        return t_full, t_res

    def select_action(self, state: SessionState) -> DecisionResult:
        t0 = time.perf_counter_ns()

        obs_r = self.ctx.rtt_ms
        obs_l = self.ctx.loss_pct
        obs_b = self.ctx.bw_mbps

        # Step 1: Mandatory Security Gate (identical across ALL policies)
        permitted, gate_reason = evaluate_security_gate(state, self.hard_h)
        if not permitted:
            dt = (time.perf_counter_ns() - t0) / 1e6
            return DecisionResult("FULL", gate_reason, 0.0, 0.0, obs_r, obs_l, obs_b, dt)

        # Step 2: Policy-specific choice when both FULL and RESUME are permitted
        if self.policy == "B1":
            action, reason = "FULL", "policy:B1_always_full"
            s_full, s_res = 0.0, 0.0

        elif self.policy == "B2":
            if state.fresh_hybrid_age_sec >= self.soft_s:
                action, reason = "FULL", "policy:B2_soft_interval_S"
            else:
                action, reason = "RESUME", "policy:B2_resume_before_S"
            s_full, s_res = 0.0, 0.0

        elif self.policy == "B3":
            action, reason = "RESUME", "policy:B3_max_resumption"
            s_full, s_res = 0.0, 0.0

        elif self.policy in ("P", "P_ablation"):
            if self.policy == "P_ablation":
                use_r = float(self.ablation_ctx["rtt_ms"])
                use_l = float(self.ablation_ctx["loss_pct"])
                use_b = float(self.ablation_ctx["bw_mbps"])
            else:
                use_r, use_l, use_b = obs_r, obs_l, obs_b

            t_full, t_res = self._predict_costs(use_r, use_l, use_b)
            u = max(0.0, (state.fresh_hybrid_age_sec - self.soft_s) / (self.hard_h - self.soft_s))
            penalty = self.lam * (u ** 2)

            s_full = t_full
            s_res = t_res + penalty
            if s_full < s_res:
                action = "FULL"
                reason = f"policy:{self.policy}_score_favors_full"
            else:
                action = "RESUME"
                reason = f"policy:{self.policy}_score_favors_resume"
        else:
            raise ValueError(f"Unknown policy: {self.policy}")

        dt = (time.perf_counter_ns() - t0) / 1e6
        return DecisionResult(action, reason, s_full, s_res, obs_r, obs_l, obs_b, dt)


if __name__ == "__main__":
    # Built-in sanity test: compare P's decision at age A_h=30s (halfway between S=20s and H=40s)
    # under N1 (stable) vs N3 (impaired) for W1!
    print("=== PQTLS-Med Controller Self-Test (W1, S=20s, H=40s, A_h=30s) ===")
    state = SessionState(
        ticket_path="/tmp/t.pem", has_usable_ticket=True,
        ticket_origin_group="X25519MLKEM768",
        ticket_age_sec=5.0, ticket_lifetime_sec=300.0,
        fresh_hybrid_age_sec=30.0,
    )
    for label, rtt, loss, bw in [("Stable N1", 5.0, 0.0, 20.0), ("Impaired N3", 100.0, 3.0, 1.0)]:
        ctrl = PQTLSMedController("W1", "P")
        ctrl.ctx.initialized = True
        ctrl.ctx.rtt_ms, ctrl.ctx.loss_pct, ctrl.ctx.bw_mbps = rtt, loss, bw
        dec = ctrl.select_action(state)
        print(
            f"  {label:<12} -> Action={dec.action:<6} | "
            f"Score(FULL)={dec.score_full:6.2f} vs Score(RESUME)={dec.score_resume:6.2f} | "
            f"Decision time={dec.decision_time_ms:.4f} ms | {dec.reason}"
        )
