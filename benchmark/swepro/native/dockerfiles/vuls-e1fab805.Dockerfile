FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_future-architect__vuls-e1fab805afcfc92a2a615371d0ec1e667503c254-v264a82e2f4818e30f5a25e4da53b27ba119f62b5 AS official
FROM cs238n/deps-vuls-go12212
COPY --from=official /preprocess.sh /build.sh /
COPY --from=official /app /app
# Warm the native Go build cache (Scale's image carries an amd64 one) and rebuild any prebuilt binary.
RUN GOPROXY=off sh /build.sh; cd /app && echo "git-status:" && git status --porcelain | head -5
ENV PYTEST_ADDOPTS="--tb=short -v --continue-on-collection-errors --reruns=3" UV_HTTP_TIMEOUT=60 GOTOOLCHAIN=local
WORKDIR /app
ENTRYPOINT []
CMD ["tail", "-f", "/dev/null"]
