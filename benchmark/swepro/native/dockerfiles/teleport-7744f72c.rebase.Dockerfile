# Rebased onto the single-layer deps image; contents copied from the validated earlier build of this task.
FROM cs238n/old-teleport-7744f72c AS old
FROM cs238n/deps-teleport-go118
RUN apk add --no-cache binutils-gold
COPY --from=old /usr/local/bin/aarch64-linux-gnu-gcc /usr/local/bin/aarch64-linux-gnu-g++ /usr/local/bin/
COPY --from=old /preprocess.sh /build.sh /
COPY --from=old /app /app
COPY --from=old /root/.cache /root/.cache
ENV PYTEST_ADDOPTS="--tb=short -v --continue-on-collection-errors --reruns=3" UV_HTTP_TIMEOUT=60
WORKDIR /app
ENTRYPOINT []
CMD ["tail", "-f", "/dev/null"]
