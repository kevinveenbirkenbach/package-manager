ARG PKGMGR_DISTRO=none

FROM ghcr.io/kevinveenbirkenbach/base-arch:latest@sha256:6e38a0cab0dac202bc35b7bfd908f95ac806ca400df1c6fd8c3dfeb11a942bcd AS arch
FROM ghcr.io/kevinveenbirkenbach/base-debian:latest@sha256:f93485896a012732af6302aa3526ef76e55700bb02fa2e4336c8f11bbe03cbb3 AS debian
FROM ghcr.io/kevinveenbirkenbach/base-ubuntu:latest@sha256:9ea29cf7aabcb14ea60db4b282f1c718c4415653b6dd6cff7f355affaadf89fc AS ubuntu
FROM ghcr.io/kevinveenbirkenbach/base-fedora:latest@sha256:5ea22fc5e2ecade7337e6551533db418c1ee8cb9abd4ff7f2415c2c1a88e8212 AS fedora
FROM ghcr.io/kevinveenbirkenbach/base-centos:latest@sha256:18a3ba423b78ebe1d9e16dc1754d607923c592801afb4204bde0705889df5b66 AS centos
FROM scratch AS none

FROM ${PKGMGR_DISTRO}

SHELL ["/bin/bash", "-lc"]

WORKDIR /build

COPY . .

RUN set -eu; \
  echo "Building and installing package-manager via make install..."; \
  PKGMGR_BUILDS_IMAGE=1 make install; \
  bash scripts/docker/runtime-user.sh; \
  rm -rf /build

COPY scripts/docker/entry.sh /usr/local/bin/docker-entry.sh

WORKDIR /opt/src/pkgmgr
USER 30000:30000
HEALTHCHECK NONE
ENTRYPOINT ["/usr/local/bin/docker-entry.sh"]
CMD ["pkgmgr", "--help"]
