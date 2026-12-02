#!/usr/bin/env python3
"""
Mandatory Security Gate shared identically across B1, B2, B3, P, and Ablation.
Security rules are checked independently and are NEVER traded off for speed.
"""

from dataclasses import dataclass
from typing import Tuple


@dataclass
class SessionState:
    ticket_path: str = ""
    has_usable_ticket: bool = False
    ticket_origin_group: str = ""
    ticket_peer_id: str = "pqtls-server"   # Authenticated server identity bound to the saved ticket
    ticket_age_sec: float = 0.0            # A_t: resets when a new ticket arrives
    ticket_lifetime_sec: float = 0.0
    fresh_hybrid_age_sec: float = 0.0      # A_h: ONLY resets on verified FULL X25519MLKEM768
    expected_peer_id: str = "pqtls-server"
    current_peer_id: str = "pqtls-server"
    auth_epoch: int = 1
    ticket_auth_epoch: int = 1
    reauth_required: bool = False

    def advance_clock(self, delta_sec: float) -> None:
        """Advance both independent session clocks consistently by elapsed delta_sec."""
        if delta_sec > 0.0:
            self.fresh_hybrid_age_sec += delta_sec
            if self.has_usable_ticket:
                self.ticket_age_sec += delta_sec


def evaluate_security_gate(state: SessionState, hard_limit_h_sec: float) -> Tuple[bool, str]:
    """
    Returns (resumption_allowed, reason).
    If False, caller MUST perform a fresh full X25519MLKEM768 handshake.
    """
    if not state.has_usable_ticket or not state.ticket_path:
        return False, "gate:no_usable_ticket"

    if state.ticket_origin_group != "X25519MLKEM768":
        return False, "gate:non_hybrid_ticket_origin"

    if state.current_peer_id != state.expected_peer_id or state.ticket_peer_id != state.current_peer_id:
        return False, "gate:peer_identity_changed"

    if state.auth_epoch != state.ticket_auth_epoch:
        return False, "gate:authorization_state_changed"

    if state.reauth_required:
        return False, "gate:reauthentication_requested"

    # Independent Check 1: Ticket lifetime (A_t)
    if state.ticket_lifetime_sec <= 0 or state.ticket_age_sec >= state.ticket_lifetime_sec:
        return False, "gate:ticket_expired"

    # Independent Check 2: Mandatory freshness since last FULL hybrid handshake (A_h)
    # Note: Receiving a newer ticket during resumption NEVER resets A_h.
    if state.fresh_hybrid_age_sec >= hard_limit_h_sec:
        return False, "gate:hard_freshness_limit_H"

    return True, "gate:resumption_permitted"
