ARG PKGMGR_DISTRO=none

FROM ghcr.io/kevinveenbirkenbach/base-arch:latest@sha256:dc6f47a717968f1e6957d7bdfc0686e587e2315f2cb08e1fd2d16aa8b52baafa AS arch
FROM ghcr.io/kevinveenbirkenbach/base-debian:latest@sha256:39713c89122dd9da64894868222e2f0f1d0be8e8890f9a2428a04fe04f6c2f9c AS debian
FROM ghcr.io/kevinveenbirkenbach/base-ubuntu:latest@sha256:19b1f4b4fae34be75a24eb4091d7d2e5687f5b0cb19a7150f985763227798022 AS ubuntu
FROM ghcr.io/kevinveenbirkenbach/base-fedora:latest@sha256:43832809122478b45dd7ac17ac727842590c7950e0019e500b1f85b7df87f856 AS fedora
FROM ghcr.io/kevinveenbirkenbach/base-centos:latest@sha256:0535f5eb97796cd58dbb8eeddc1e9d8963203a2dc53358d26e5234bb03287d9b AS centos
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
