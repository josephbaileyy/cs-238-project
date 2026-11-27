# Shared layer: native toolchain matching Scale + union (single layer) of the tasks' Go module caches.
FROM golang:1.24.3-bookworm
RUN apt-get update && apt-get install -y git bash build-essential python3 python3-pip python3-setuptools python-is-python3 perl && rm -rf /var/lib/apt/lists/*
COPY --from=cs238n/old-deps-flipt-go1243 /go/pkg/mod /go/pkg/mod
