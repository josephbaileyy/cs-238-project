FROM cs238n/tutanota-f373ac38
# @tutao/better-sqlite3-sqlcipher bundles static OpenSSL 1.1.1d only for linux-x64; add Debian bullseye's static
# arm64 libcrypto (1.1.1w, same 1.1.1 ABI) as OpenSSL-linux-arm64, then rebuild the test bundle natively as Scale's build.sh does.
RUN cd /app/node_modules/better-sqlite3/deps && mkdir -p /tmp/sq && tar -xzf sqlcipher.tar.gz -C /tmp/sq \
 && mkdir -p /tmp/sq/OpenSSL-linux-arm64 && cp /usr/lib/aarch64-linux-gnu/libcrypto.a /tmp/sq/OpenSSL-linux-arm64/ \
 && tar -czf sqlcipher.tar.gz -C /tmp/sq . && rm -rf /tmp/sq \
 && cd /app/test && node TestBuilder.js && cd /app && git status --porcelain | head -5
