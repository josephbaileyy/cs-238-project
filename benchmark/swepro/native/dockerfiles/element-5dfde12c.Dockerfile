FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_element-hq__element-web-5dfde12c1c1c0b6e48f17e3405468593e39d9492-vnan AS official
FROM node:22.15.0-bullseye
RUN sed -i "/security/d" /etc/apt/sources.list && apt-get update && apt-get install -y --no-install-recommends git build-essential python3 python3-pip python3-setuptools python-is-python3 bash curl ca-certificates ripgrep && apt-get clean && rm -rf /var/lib/apt/lists/*
COPY --from=official /preprocess.sh /build.sh /
COPY --from=official /app /app
COPY fix_node_platform.sh /usr/local/sbin/fix_node_platform.sh
RUN sh /usr/local/sbin/fix_node_platform.sh && cd /app && echo git-status: && git status --porcelain | head -5
ENV PYTEST_ADDOPTS="--tb=short -v --continue-on-collection-errors --reruns=3" UV_HTTP_TIMEOUT=60 PYTHONPATH=/app/lib:/app
WORKDIR /app
ENTRYPOINT []
CMD ["tail", "-f", "/dev/null"]
