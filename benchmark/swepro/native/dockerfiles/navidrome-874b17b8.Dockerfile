FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_navidrome__navidrome-874b17b8f614056df0ef021b5d4f977341084185 AS official
FROM cs238n/deps-navidrome-go1243
COPY --from=official /preprocess.sh /build.sh /
COPY --from=official /app /app
# Warm the native Go build cache (Scale's image carries an amd64 one) and rebuild any prebuilt binary.
RUN cd /app && GOPROXY=off go build -tags netgo -o navidrome . || echo WARM-FAILED; cd /app && echo "git-status:" && git status --porcelain | head -5
ENV PYTEST_ADDOPTS="--tb=short -v --continue-on-collection-errors --reruns=3" UV_HTTP_TIMEOUT=60 GOTOOLCHAIN=local
WORKDIR /app
ENTRYPOINT []
CMD ["tail", "-f", "/dev/null"]
