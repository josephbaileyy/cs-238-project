# Shared layer for teleport tasks on Go 1.16 / Debian 11: toolchain + union of the tasks' Go module caches.
FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_gravitational__teleport-1316e6728a3ee2fc124e2ea0cc6a02044c87a144-v626ec2a48416b10a88641359a169d99e935ff037 AS a
FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_gravitational__teleport-f432a71a13e698b6e1c4672a2e9e9c1f32d35c12 AS b
FROM golang:1.16.15-bullseye
RUN sed -i "/security/d" /etc/apt/sources.list && apt-get update && apt-get install -y --no-install-recommends git bash build-essential python3 python3-pip python3-setuptools python-is-python3 ripgrep && apt-get clean && rm -rf /var/lib/apt/lists/*
COPY --from=a /go/pkg/mod /go/pkg/mod
COPY --from=b /go/pkg/mod /go/pkg/mod
