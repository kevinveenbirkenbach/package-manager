ARG PKGMGR_DISTRO=none

FROM ghcr.io/kevinveenbirkenbach/base-arch:latest@sha256:e1469f8813fcc36004c858a6b3abb0a9d1d0fc277fbe53d330eea5e199519f0e AS arch
FROM ghcr.io/kevinveenbirkenbach/base-debian:latest@sha256:d2ecfa81ff055debaf14ffff5686cb87d77407457744c965de72260d8a917e12 AS debian
FROM ghcr.io/kevinveenbirkenbach/base-ubuntu:latest@sha256:f7d58159a74fe42e6551ab7142e42d1922f6b9bbd10d12e3ef59703f414365c1 AS ubuntu
FROM ghcr.io/kevinveenbirkenbach/base-fedora:latest@sha256:f9535bb0bda98231417ee824e413cb92acd194dd06a3751769a04570332053f1 AS fedora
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
