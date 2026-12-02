FROM golang:1.24 AS build
RUN CGO_ENABLED=0 go install github.com/minio/minio@RELEASE.2025-04-22T22-12-26Z
FROM gcr.io/distroless/static-debian12
COPY --from=build /go/bin/minio /minio
ENTRYPOINT ["/minio"]
