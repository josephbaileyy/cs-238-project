# Shared layer for teleport tasks on Go 1.18 / Alpine 3.17.
FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_gravitational__teleport-65438e6e44b6ce51458d09b7bb028a2797cfb0ea-vce94f93ad1030e3136852817f2423c1b3ac37bc4 AS a
FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_gravitational__teleport-7744f72c6eb631791434b648ba41083b5f6d2278-vce94f93ad1030e3136852817f2423c1b3ac37bc4 AS b
FROM golang:1.18.10-alpine3.17
RUN apk add --no-cache git bash build-base python3 py3-pip py3-setuptools make curl libbpf-dev linux-headers clang llvm libelf-static zlib-static
COPY --from=a /go/pkg/mod /go/pkg/mod
COPY --from=b /go/pkg/mod /go/pkg/mod
