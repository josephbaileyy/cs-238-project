# Shared layer for teleport tasks on Go 1.16 / Debian 11: toolchain + union (single layer) of the tasks' Go module caches.
FROM golang:1.16.15-bullseye
RUN sed -i "/security/d" /etc/apt/sources.list && apt-get update && apt-get install -y --no-install-recommends git bash build-essential python3 python3-pip python3-setuptools python-is-python3 ripgrep && apt-get clean && rm -rf /var/lib/apt/lists/*
COPY --from=cs238n/old-deps-teleport-go116 /go/pkg/mod /go/pkg/mod
