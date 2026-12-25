# Installation and ways to run pkgmgr

pkgmgr runs in three ways: installed with `make`, through Nix without an
installation, or inside a Docker container. Every way gives the same
command line and the same commands.

## Install with make

Download the repository:

```bash
git clone https://github.com/kevinveenbirkenbach/package-manager.git
cd package-manager
```

Install it:

```bash
sudo make install
```

### System dependencies (optional)

The system packages that the `make` commands need are installed by this
script. Run it before any `make` command:

```bash
scripts/installation/dependencies.sh
```

The script detects the operating system and installs the system packages
for it.

### Setup modes

Three `make` targets set pkgmgr up for a user:

| Command | Does |
| --- | --- |
| `make setup-nix` | runs `python3 -m pkgmgr install` with the system Python; creates no venv |
| `make setup-venv` | runs `make setup-nix`, then creates the venv `~/.venvs/pkgmgr`, installs pkgmgr into it and adds its activation to `~/.bashrc` and `~/.zshrc` |
| `make setup` | the same as `make setup-venv` |

Use `make setup` for CI, servers, containers and development:

```bash
make setup
```

Activate the venv in a shell that was open before the setup:

```bash
source ~/.venvs/pkgmgr/bin/activate
```

## Run through Nix, without an installation

```bash
nix run github:kevinveenbirkenbach/package-manager#pkgmgr -- --help
```

## Run in Docker

pkgmgr runs inside Docker containers for CI, tests and isolated work:

```bash
docker run --rm -it \
  -v "$PWD":/src \
  -w /src \
  ghcr.io/kevinveenbirkenbach/pkgmgr:stable \
  pkgmgr --help
```

[Docker images](docker-images.md) lists the images and their tags, and
explains the user the images run as.

## Run in the virtual environment

After activating the venv:

```bash
pkgmgr --help
```

So there are three choices: Nix without an installation, a prebuilt Docker
image, or an isolated venv on the machine. The commands behave the same in
each.

## The version of pkgmgr itself

`pkgmgr --version` prints the version of the running pkgmgr. It does not
read the configuration.

`pkgmgr --version --json` prints `{"version": ..., "features": [...]}` for
scripts. A script should check for a feature, not compare version numbers.

`pkgmgr version` reports the versions of a repository instead. See
[version](commands/releases/version.md) and
[ADR 0001](adr/0001-version-semantics.md).
