FROM ubuntu:26.04

ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update && apt-get install -y --no-install-recommends \
    openssl libssl-dev g++ iproute2 iputils-ping ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY src/ /app/src/

RUN g++ -O2 -Wall -Wextra /app/src/server.cpp -o /app/server -lssl -lcrypto && \
    g++ -O2 -Wall -Wextra /app/src/client.cpp -o /app/client -lssl -lcrypto
