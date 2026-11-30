FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_navidrome__navidrome-69e0a266f48bae24a11312e9efbe495a337e4c84 AS official
FROM cs238n/deps-navidrome-go1243
COPY --from=official /preprocess.sh /build.sh /
COPY --from=official /app /app
# Warm the native Go build cache (Scale's image carries an amd64 one) and rebuild any prebuilt binary.
RUN cd /app && GOPROXY=off go build -tags netgo -o navidrome . || echo WARM-FAILED; cd /app && echo "git-status:" && git status --porcelain | head -5
ENV PYTEST_ADDOPTS="--tb=short -v --continue-on-collection-errors --reruns=3" UV_HTTP_TIMEOUT=60 GOTOOLCHAIN=local
WORKDIR /app
ENTRYPOINT []
CMD ["tail", "-f", "/dev/null"]
