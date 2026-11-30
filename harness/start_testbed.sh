#!/usr/bin/env bash
set -e

# 1. Remove any old testbed containers so restarts never conflict
docker rm -f pqtls-server pqtls-w1 pqtls-w2 >/dev/null 2>&1 || true

# 2. Create an isolated private Docker network if it does not exist yet
docker network inspect pqtls-net >/dev/null 2>&1 || docker network create pqtls-net

# 3. Start the Hospital Server container
docker run -d \
  --name pqtls-server \
  --network pqtls-net \
  --cap-add=NET_ADMIN \
  -v "$PWD/certs:/app/certs:ro" \
  pqtls-med:1.0 \
  /app/server --port 4433 --cert /app/certs/server.crt --key /app/certs/server.key

# 4. Start W1 (Wearable-like: 0.5 CPU, 128 MB RAM, swap disabled)
docker run -d \
  --name pqtls-w1 \
  --network pqtls-net \
  --cpus="0.5" \
  --memory="128m" \
  --memory-swap="128m" \
  --cap-add=NET_ADMIN \
  -v "$PWD/certs:/app/certs:ro" \
  pqtls-med:1.0 \
  sleep infinity

# 5. Start W2 (Bedside-like: 1.0 CPU, 256 MB RAM, swap disabled)
docker run -d \
  --name pqtls-w2 \
  --network pqtls-net \
  --cpus="1.0" \
  --memory="256m" \
  --memory-swap="256m" \
  --cap-add=NET_ADMIN \
  -v "$PWD/certs:/app/certs:ro" \
  pqtls-med:1.0 \
  sleep infinity

echo "Testbed containers running:"
docker ps --filter "name=pqtls-" --format "table {{.Names}}\t{{.Status}}"
