FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_NodeBB__NodeBB-8168c6c40707478f71b8af60300830fe554c778c-vf2cf3cbd463b7ad942381f1c6d077626485a1e9e AS official
FROM node:18.20.8-bullseye
RUN sed -i '/debian-security/d' /etc/apt/sources.list && apt-get update && apt-get install -y --no-install-recommends git python3 python3-pip python3-setuptools python-is-python3 redis-server && apt-get clean && rm -rf /var/lib/apt/lists/*
ENV SETUP='{ "url": "http://127.0.0.1:4567/forum", "secret": "abcdef", "admin:username": "admin", "admin:email": "test@example.org", "admin:password": "hAN3Eg8W", "admin:password:confirm": "hAN3Eg8W", "database": "redis", "redis:host": "127.0.0.1", "redis:port": 6379, "redis:password": "", "redis:database": 0 }'
ENV CI='{ "host": "127.0.0.1", "database": 1, "port": 6379 }'
COPY --from=official /preprocess.sh /build.sh /
COPY --from=official /app /app
# sharp 0.28.3 ships prebuilt libvips per platform; reinstall the same version for arm64 in isolation and swap it in
RUN mkdir /tmp/sh && cd /tmp/sh && npm init -y >/dev/null && npm install --no-audit --no-fund sharp@0.28.3 && rm -rf /app/node_modules/sharp && cp -a node_modules/sharp /app/node_modules/sharp && cd /app && rm -rf /tmp/sh && node -e "require('sharp'); console.log('sharp ok')"
ENV PYTEST_ADDOPTS="--tb=short -v --continue-on-collection-errors --reruns=3" UV_HTTP_TIMEOUT=60
WORKDIR /app
ENTRYPOINT []
CMD ["tail", "-f", "/dev/null"]
