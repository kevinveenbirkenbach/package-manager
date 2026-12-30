ARG PKGMGR_DISTRO=none

FROM ghcr.io/kevinveenbirkenbach/base-arch:latest@sha256:3543484ec33c0645c8432bacd7041a200ebc4c12302a518369e83ef6f43b18cf AS arch
FROM ghcr.io/kevinveenbirkenbach/base-debian:latest@sha256:f93485896a012732af6302aa3526ef76e55700bb02fa2e4336c8f11bbe03cbb3 AS debian
FROM ghcr.io/kevinveenbirkenbach/base-ubuntu:latest@sha256:f7d58159a74fe42e6551ab7142e42d1922f6b9bbd10d12e3ef59703f414365c1 AS ubuntu
FROM ghcr.io/kevinveenbirkenbach/base-fedora:latest@sha256:6eec37fa87b40ef12d5d831c7c19c9f967740de4f3379318d094989b5340ca8a AS fedora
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
