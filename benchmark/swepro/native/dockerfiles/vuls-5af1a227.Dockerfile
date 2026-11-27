FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_future-architect__vuls-5af1a227339e46c7abf3f2815e4c636a0c01098e AS official
FROM golang:1.24.3-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends git bash build-essential python3 python3-pip python3-setuptools python-is-python3 openssl clang unzip gcc nodejs npm wget && rm -rf /var/lib/apt/lists/* && rm -f /usr/bin/python && ln -s /usr/bin/python3 /usr/bin/python
COPY --from=official /go/pkg /go/pkg
COPY --from=official /preprocess.sh /build.sh /
COPY --from=official /app /app
ENV GOTOOLCHAIN=local
ENV PYTEST_ADDOPTS="--tb=short -v --continue-on-collection-errors --reruns=3" UV_HTTP_TIMEOUT=60
WORKDIR /app
ENTRYPOINT []
CMD ["tail", "-f", "/dev/null"]
