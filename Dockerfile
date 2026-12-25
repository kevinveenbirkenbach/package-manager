ARG PKGMGR_DISTRO=none

FROM ghcr.io/kevinveenbirkenbach/base-arch:latest@sha256:fa4c20d271d212e542dc3abd12711e282dbff13d32373ea2a27c08e4190873d9 AS arch
FROM ghcr.io/kevinveenbirkenbach/base-debian:latest@sha256:f93485896a012732af6302aa3526ef76e55700bb02fa2e4336c8f11bbe03cbb3 AS debian
FROM ghcr.io/kevinveenbirkenbach/base-ubuntu:latest@sha256:c24bfa346b03fe20b89187d4ade193cd84210e952a04d95a4f82c28ba7b4847d AS ubuntu
FROM ghcr.io/kevinveenbirkenbach/base-fedora:latest@sha256:30ef29f01a718d33eacec640540ee19ebf72e2d69fb23c36f3f661eddd4222dc AS fedora
FROM ghcr.io/kevinveenbirkenbach/base-centos:latest@sha256:18a3ba423b78ebe1d9e16dc1754d607923c592801afb4204bde0705889df5b66 AS centos
FROM scratch AS none

FROM ${PKGMGR_DISTRO}

SHELL ["/bin/bash", "-lc"]

WORKDIR /build

COPY . .

RUN set -eu; \
  echo "Building and installing package-manager via make install..."; \
  make install; \
  bash scripts/docker/runtime-user.sh; \
  rm -rf /build

COPY scripts/docker/entry.sh /usr/local/bin/docker-entry.sh

WORKDIR /opt/src/pkgmgr
USER 30000:30000
HEALTHCHECK NONE
ENTRYPOINT ["/usr/local/bin/docker-entry.sh"]
CMD ["pkgmgr", "--help"]
