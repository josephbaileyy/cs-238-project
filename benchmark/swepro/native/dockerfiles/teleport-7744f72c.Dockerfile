FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_gravitational__teleport-7744f72c6eb631791434b648ba41083b5f6d2278-vce94f93ad1030e3136852817f2423c1b3ac37bc4 AS official
FROM cs238n/deps-teleport-go118
COPY --from=official /preprocess.sh /build.sh /
COPY --from=official /app /app
# Rebuild Scale's prebuilt binaries for arm64 (this also warms the native Go build cache, as Scale's image has for amd64).
# Go on linux/arm64 links with -fuse-ld=gold; Alpine ships gold separately.
RUN apk add --no-cache binutils-gold && printf '#!/bin/sh\nexec gcc "$@"\n' > /usr/local/bin/aarch64-linux-gnu-gcc && printf '#!/bin/sh\nexec g++ "$@"\n' > /usr/local/bin/aarch64-linux-gnu-g++ && chmod +x /usr/local/bin/aarch64-linux-gnu-g* && sed -i -e 's/GOARCH=amd64/GOARCH=$(go env GOARCH)/' -e 's/^make /make CC=gcc /' /build.sh && rm -f /app/build/teleport /app/build/tctl /app/build/tsh /app/build/tbot && GOFLAGS=-mod=mod GOPROXY=off sh /build.sh && ls -la /app/build && test -x /app/build/tsh
ENV PYTEST_ADDOPTS="--tb=short -v --continue-on-collection-errors --reruns=3" UV_HTTP_TIMEOUT=60
WORKDIR /app
ENTRYPOINT []
CMD ["tail", "-f", "/dev/null"]
