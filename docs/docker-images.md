# Docker images

pkgmgr publishes one image per distribution. Each image installs pkgmgr as
a package of that distribution on top of the matching base image from
[base-images](https://github.com/kevinveenbirkenbach/base-images). Every
image is a manifest list for `linux/amd64` and `linux/arm64`.

All images live under `ghcr.io/kevinveenbirkenbach/`.

## Tags

| Tag | Contains |
| --- | --- |
| `pkgmgr-<distro>:latest` | newest build of the newest release on `main` |
| `pkgmgr-<distro>:stable` | newest build of the release the git tag `stable` marks |
| `pkgmgr-<distro>:<major>` | newest build of the newest release of that major |
| `pkgmgr-<distro>:<major>.<minor>` | newest build of the newest release of that minor |
| `pkgmgr-<distro>:<version>` | newest build of that release |
| `pkgmgr-<distro>:<version>.<unix-ts>` | one build, never moves |

`<distro>` is one of `arch`, `debian`, `ubuntu`, `fedora`, `centos`. The
Arch image is also published without the suffix, so `pkgmgr:stable` and
`pkgmgr-arch:stable` are the same image.

`<version>` is the pkgmgr release and `<unix-ts>` the build time. So
`2.3.0.1767225600` is a full version that an updater can order and pin.
Every tag of one build points at the same image.

## When tags move

`stable` moves only after "Mark stable commit" has moved the git tag
`stable`. That workflow does so after every test of the release passed.

A release that was [finished on a branch of its own](commands/releases/release.md)
needs a green run with exactly its files. Its pull request is one, unless main
already had other work when it ran. Then test the version itself and repeat the
workflow:

```bash
gh workflow run ci.yml --ref vX.Y.Z
```

Two releases are rebuilt on the newest base image every day at 03:00 UTC,
after the daily 00:00 UTC build of base-images, and on demand through the
manual trigger of the workflow:

- The newest `vX.Y.Z` release on `main`. The rebuild moves `latest`, its
  prefixes and `<version>`, and adds `<version>.<unix-ts>`.
- The release the git tag `stable` marks, when that is an older one. The
  rebuild moves `stable` and `<version>` and adds its own
  `<version>.<unix-ts>`. It moves a prefix only while this release is still
  the newest of that prefix.

With newest `2.4.0` and stable `2.3.0`, `2.4.0` takes `latest`, `2` and
`2.4`, and `2.3.0` takes `stable` and `2.3`. A security update in
base-images therefore reaches everyone who pinned a major, a minor or a
release, or who follows `stable`.

Each release is compared with its own published build, one platform at a
time, against the image `<version>-<arch>` such as `2.4.0-amd64`. The
comparison covers the installed packages and the name, UID and GID of the
default user. A rebuild that equals the published one on a platform pushes
nothing for it, because a new timestamp tag would make every pin bump for
no change. A tag of that release that does not show the published build
yet, such as `stable` right after "Mark stable commit", is moved without a
new timestamp.

A rebuild runs the build scripts of the release it rebuilds, not those of
`main`. The skip and the tag rules above therefore only hold for releases
tagged after this scheme landed. The scripts of an earlier release know no
aliases: its merge step fails and leaves its tags where they are, until a
newer release replaces it as the newest and the stable one.

For an environment that carries the system dependencies but no pkgmgr,
pull `base-<distro>` from
[base-images](https://github.com/kevinveenbirkenbach/base-images).

## Base images

The `Dockerfile` names the base image of each distribution by its digest,
so tests and local builds of one commit always start from the same
foundation. Dependabot proposes newer digests as one grouped pull request.
Published images do not wait for it: they take the newest image behind the
tag of the pin, so that a security update arrives the same day. The log names
its digest, for releases from 2.21.0 on.

A plain `docker build .` fails, because it names no distribution.
`make build` passes the one in `PKGMGR_DISTRO`. To test an unpublished base
image, replace the pinned one for a local build:

```bash
BASE_IMAGE=<image> PKGMGR_DISTRO=debian make build
```

## Nix in the images

The images hold Nix, but no channel of nixpkgs, so `<nixpkgs>` names nothing
there. pkgmgr takes its packages from the flake of a repository and needs none.
Arch images never had one. In a running container this adds it:

```bash
bin="$(dirname "$(readlink -f "$(command -v nix)")")"
"${bin}/nix-channel" --add https://channels.nixos.org/nixpkgs-unstable nixpkgs
"${bin}/nix-channel" --update
```

## Running an image

```bash
docker run --rm -it \
  -v "$PWD":/src \
  -w /src \
  ghcr.io/kevinveenbirkenbach/pkgmgr:stable \
  pkgmgr --help
```

The images run as the unprivileged user `nix`, which owns the Nix store
under `/nix`. Its UID differs from yours, so it cannot write into a
directory mounted from the host, such as `"$PWD"` above. Pass `--user root`
for commands that write there and for steps that install packages of the
distribution, such as `REINSTALL_PKGMGR=1` or `make install`.
