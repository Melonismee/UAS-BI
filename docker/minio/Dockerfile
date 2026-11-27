FROM golang:1.24-bookworm AS build
ENV CGO_ENABLED=0 GOBIN=/build
RUN go install github.com/minio/minio@RELEASE.2025-10-15T17-29-55Z \
    && go install github.com/minio/mc@RELEASE.2025-08-13T08-35-41Z

FROM debian:bookworm-slim
COPY --from=build /build/minio /build/mc /usr/local/bin/
COPY init.sh raw-policy.json /opt/nhg/
