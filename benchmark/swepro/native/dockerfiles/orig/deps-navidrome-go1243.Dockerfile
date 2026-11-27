# Shared layer: native toolchain matching Scale + union of the tasks' Go module caches.
FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_navidrome__navidrome-69e0a266f48bae24a11312e9efbe495a337e4c84 AS s0
FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_navidrome__navidrome-874b17b8f614056df0ef021b5d4f977341084185 AS s1
FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_navidrome__navidrome-bf2bcb12799b21069f137749e0c331f761d1f693 AS s2
FROM golang:1.24.3-bookworm
RUN apt-get update && apt-get install -y curl git pkg-config build-essential cmake g++ zlib1g-dev libutfcpp-dev python3 python3-pip python3-setuptools python-is-python3 && rm -rf /var/lib/apt/lists/*
RUN curl -L https://github.com/taglib/taglib/archive/refs/tags/v2.0.2.tar.gz -o /tmp/taglib.tar.gz && tar -xzf /tmp/taglib.tar.gz -C /tmp && cd /tmp/taglib-2.0.2 && cmake . && make -j$(nproc) && make install && ldconfig && rm -rf /tmp/taglib*
RUN curl -fsSL https://deb.nodesource.com/setup_20.x | bash - && apt-get install -y nodejs && rm -rf /var/lib/apt/lists/*
COPY --from=s0 /go/pkg/mod /go/pkg/mod
COPY --from=s1 /go/pkg/mod /go/pkg/mod
COPY --from=s2 /go/pkg/mod /go/pkg/mod
