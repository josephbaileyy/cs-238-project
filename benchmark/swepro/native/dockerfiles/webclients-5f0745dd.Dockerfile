FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_protonmail__webclients-5f0745dd6993bb1430a951c62a49807c6635cd77 AS official
FROM node:16.20.2-alpine3.18
RUN apk add --no-cache bash build-base chromium coreutils firefox g++ gcc git libc-utils libstdc++ make py3-pip python3
COPY --from=official /preprocess.sh /build.sh /
COPY --from=official /app /app
COPY fix_node_platform.sh /usr/local/sbin/fix_node_platform.sh
RUN sh /usr/local/sbin/fix_node_platform.sh && cd /app && echo git-status: && git status --porcelain | head -5
ENV PYTEST_ADDOPTS="--tb=short -v --continue-on-collection-errors --reruns=3" UV_HTTP_TIMEOUT=60 PYTHONPATH=/app/lib:/app
WORKDIR /app
ENTRYPOINT []
CMD ["tail", "-f", "/dev/null"]
