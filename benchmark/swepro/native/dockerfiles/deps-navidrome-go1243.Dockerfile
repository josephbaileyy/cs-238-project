# Shared layer: native toolchain matching Scale + union (single layer) of the tasks' Go module caches.
FROM golang:1.24.3-bookworm
RUN apt-get update && apt-get install -y curl git pkg-config build-essential cmake g++ zlib1g-dev libutfcpp-dev python3 python3-pip python3-setuptools python-is-python3 && rm -rf /var/lib/apt/lists/*
RUN curl -L https://github.com/taglib/taglib/archive/refs/tags/v2.0.2.tar.gz -o /tmp/taglib.tar.gz && tar -xzf /tmp/taglib.tar.gz -C /tmp && cd /tmp/taglib-2.0.2 && cmake . && make -j$(nproc) && make install && ldconfig && rm -rf /tmp/taglib*
RUN curl -fsSL https://deb.nodesource.com/setup_20.x | bash - && apt-get install -y nodejs && rm -rf /var/lib/apt/lists/*
COPY --from=cs238n/old-deps-navidrome-go1243 /go/pkg/mod /go/pkg/mod
