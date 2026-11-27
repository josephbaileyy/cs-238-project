FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_tutao__tutanota-f373ac3808deefce8183dad8d16729839cc330c1-v2939aa9f4356f0dc9f523ee5ce19d09e08ab979b AS official
FROM node:18.20.8-bullseye
RUN sed -i "/security/d" /etc/apt/sources.list && apt-get update && apt-get install -y --no-install-recommends git bash python3 python3-pip python3-setuptools python-is-python3 build-essential libnode-dev xvfb libgtk-3-0 libgbm-dev libnss3-dev libxss1 libasound2 libsecret-1-dev pkg-config ripgrep && apt-get clean && rm -rf /var/lib/apt/lists/*
COPY --from=official /preprocess.sh /build.sh /
COPY --from=official /app /app
COPY fix_node_platform.sh /usr/local/sbin/fix_node_platform.sh
RUN sh /usr/local/sbin/fix_node_platform.sh && cd /app && echo git-status: && git status --porcelain | head -5
ENV PYTEST_ADDOPTS="--tb=short -v --continue-on-collection-errors --reruns=3" UV_HTTP_TIMEOUT=60 PYTHONPATH=/app/lib:/app
WORKDIR /app
ENTRYPOINT []
CMD ["tail", "-f", "/dev/null"]
