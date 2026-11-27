FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_gravitational__teleport-1316e6728a3ee2fc124e2ea0cc6a02044c87a144-v626ec2a48416b10a88641359a169d99e935ff037 AS official
FROM cs238n/deps-teleport-go116
COPY --from=official /preprocess.sh /build.sh /
COPY --from=official /app /app
# Rebuild Scale's prebuilt binaries for arm64 (this also warms the native Go build cache, as Scale's image has for amd64).
RUN sed -i -e 's/GOARCH=amd64/GOARCH=$(go env GOARCH)/' -e 's/^make /make CC=gcc /' /build.sh && rm -f /app/build/teleport /app/build/tctl /app/build/tsh /app/build/tbot && GOFLAGS=-mod=mod GOPROXY=off sh /build.sh && ls -la /app/build && test -x /app/build/tsh
ENV PYTEST_ADDOPTS="--tb=short -v --continue-on-collection-errors --reruns=3" UV_HTTP_TIMEOUT=60
WORKDIR /app
ENTRYPOINT []
CMD ["tail", "-f", "/dev/null"]
