# Shared layer: native toolchain matching Scale + union of the tasks' Go module caches.
FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_future-architect__vuls-e1fab805afcfc92a2a615371d0ec1e667503c254-v264a82e2f4818e30f5a25e4da53b27ba119f62b5 AS s0
FROM golang:1.22.12-alpine3.21
# binutils-gold: Go on linux/arm64 links with -fuse-ld=gold (not needed on amd64)
RUN apk update && apk add --no-cache git bash build-base python3 py3-pip py3-setuptools openssh-client binutils-gold
COPY --from=s0 /go/pkg/mod /go/pkg/mod
