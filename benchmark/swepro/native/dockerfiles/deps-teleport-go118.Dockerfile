# Shared layer for teleport tasks on Go 1.18 / Alpine 3.17.
FROM golang:1.18.10-alpine3.17
RUN apk add --no-cache git bash build-base python3 py3-pip py3-setuptools make curl libbpf-dev linux-headers clang llvm libelf-static zlib-static
COPY --from=cs238n/old-deps-teleport-go118 /go/pkg/mod /go/pkg/mod
