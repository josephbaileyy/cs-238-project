FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_navidrome__navidrome-31799662706fedddf5bcc1a76b50409d1f91d327 AS official
FROM golang:1.24.3-bookworm
RUN apt-get update && apt-get install -y curl git pkg-config build-essential cmake g++ zlib1g-dev libutfcpp-dev python3 python3-pip python3-setuptools python-is-python3 && rm -rf /var/lib/apt/lists/*
RUN curl -L https://github.com/taglib/taglib/archive/refs/tags/v2.0.2.tar.gz -o /tmp/taglib.tar.gz && tar -xzf /tmp/taglib.tar.gz -C /tmp && cd /tmp/taglib-2.0.2 && cmake . && make -j$(nproc) && make install && ldconfig && rm -rf /tmp/taglib*
RUN curl -fsSL https://deb.nodesource.com/setup_20.x | bash - && apt-get install -y nodejs && rm -rf /var/lib/apt/lists/*
COPY --from=official /go/pkg /go/pkg
COPY --from=official /preprocess.sh /build.sh /
COPY --from=official /app /app
ENV GOTOOLCHAIN=local
ENV PYTEST_ADDOPTS="--tb=short -v --continue-on-collection-errors --reruns=3" UV_HTTP_TIMEOUT=60
WORKDIR /app
ENTRYPOINT []
CMD ["tail", "-f", "/dev/null"]
