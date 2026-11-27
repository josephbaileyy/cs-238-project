# Shared layer: native toolchain matching Scale + union of the tasks' Go module caches.
FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_flipt-io__flipt-2ca5dfb3513e4e786d2b037075617cccc286d5c3 AS s0
FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_flipt-io__flipt-c1728053367c753688f114ec26e703c8fdeda125 AS s1
FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_flipt-io__flipt-e2bd19dafa7166c96b082fb2a59eb54b4be0d778 AS s2
FROM golang:1.24.3-bookworm
RUN apt-get update && apt-get install -y git bash build-essential python3 python3-pip python3-setuptools python-is-python3 perl && rm -rf /var/lib/apt/lists/*
COPY --from=s0 /go/pkg/mod /go/pkg/mod
COPY --from=s1 /go/pkg/mod /go/pkg/mod
COPY --from=s2 /go/pkg/mod /go/pkg/mod
