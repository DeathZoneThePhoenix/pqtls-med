#!/usr/bin/env bash
set -e

CLIENT="$1"
MODE="$2"

if [ -z "$CLIENT" ] || [ -z "$MODE" ]; then
  echo "Usage:"
  echo "  sudo bash harness/netem.sh <pqtls-w1|pqtls-w2> <N1|N2|N3|clear>"
  echo "  sudo bash harness/netem.sh <pqtls-w1|pqtls-w2> custom <rtt_ms> <loss_pct> <rate_mbit>"
  exit 1
fi

apply_one_side() {
  local container="$1"
  local delay="$2"
  local loss="$3"
  local rate="$4"

  if [ "$loss" = "0" ]; then
    docker exec "$container" tc qdisc replace dev eth0 root netem delay "$delay" rate "$rate"
  else
    docker exec "$container" tc qdisc replace dev eth0 root netem delay "$delay" loss "$loss" rate "$rate"
  fi
}

clear_both() {
  docker exec pqtls-server tc qdisc del dev eth0 root 2>/dev/null || true
  docker exec "$CLIENT" tc qdisc del dev eth0 root 2>/dev/null || true
}

case "$MODE" in
  N1)
    # 5 ms RTT, 0% loss, 20 Mbps
    apply_one_side pqtls-server "2.5ms" "0" "20mbit"
    apply_one_side "$CLIENT"    "2.5ms" "0" "20mbit"
    echo "[netem] Applied N1 (5ms RTT, 0% loss, 20Mbps) between $CLIENT and pqtls-server"
    ;;
  N2)
    # 50 ms RTT, ~1% round-trip loss (0.5% each way), 5 Mbps
    apply_one_side pqtls-server "25ms" "0.5%" "5mbit"
    apply_one_side "$CLIENT"    "25ms" "0.5%" "5mbit"
    echo "[netem] Applied N2 (50ms RTT, 1% loss, 5Mbps) between $CLIENT and pqtls-server"
    ;;
  N3)
    # 100 ms RTT, ~3% round-trip loss (1.5% each way), 1 Mbps
    apply_one_side pqtls-server "50ms" "1.5%" "1mbit"
    apply_one_side "$CLIENT"    "50ms" "1.5%" "1mbit"
    echo "[netem] Applied N3 (100ms RTT, 3% loss, 1Mbps) between $CLIENT and pqtls-server"
    ;;
  custom)
    # One-factor sensitivity mode for Phase B: custom rtt_ms loss_pct rate_mbit
    RTT_MS="$3"
    LOSS_PCT="$4"
    RATE_MBIT="$5"
    HALF_DELAY=$(awk "BEGIN {printf \"%.2fms\", $RTT_MS / 2}")
    HALF_LOSS=$(awk "BEGIN {if ($LOSS_PCT == 0) print \"0\"; else printf \"%.3f%%\", $LOSS_PCT / 2}")
    apply_one_side pqtls-server "$HALF_DELAY" "$HALF_LOSS" "${RATE_MBIT}mbit"
    apply_one_side "$CLIENT"    "$HALF_DELAY" "$HALF_LOSS" "${RATE_MBIT}mbit"
    echo "[netem] Applied custom (${RTT_MS}ms RTT, ${LOSS_PCT}% loss, ${RATE_MBIT}Mbps) between $CLIENT and pqtls-server"
    ;;
  clear)
    clear_both
    echo "[netem] Cleared impairments on pqtls-server and $CLIENT"
    ;;
  *)
    echo "Unknown mode: $MODE"
    exit 1
    ;;
esac
