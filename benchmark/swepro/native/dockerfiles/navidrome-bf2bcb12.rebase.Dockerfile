# Rebased onto the single-layer deps image; contents copied from the validated earlier build of this task.
FROM cs238n/old-navidrome-bf2bcb12 AS old
FROM cs238n/deps-navidrome-go1243
COPY --from=old /preprocess.sh /build.sh /
COPY --from=old /app /app
COPY --from=old /root/.cache /root/.cache
ENV PYTEST_ADDOPTS="--tb=short -v --continue-on-collection-errors --reruns=3" UV_HTTP_TIMEOUT=60 GOTOOLCHAIN=local
WORKDIR /app
ENTRYPOINT []
CMD ["tail", "-f", "/dev/null"]
