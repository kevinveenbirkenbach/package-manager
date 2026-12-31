# Installation and ways to run pkgmgr

There are two ways to install pkgmgr: with `pipx`, or with `make` and Nix.
One of them is enough. Without an installation it runs through Nix or inside
a Docker container. Every way gives the same command line and the same
commands.

| Way | Needs root | Takes | Brings |
| --- | --- | --- | --- |
| `pipx install kpmx` | only to install pipx | seconds | pkgmgr |
| `sudo make install` | yes | several minutes | a system package, and Nix |

pkgmgr calls `git`, and `gpg` to check the signatures of the default
repositories. Install them too when they are missing, on Ubuntu with
`sudo apt install git gpg`. It needs Python 3.11 or newer. On Python 3.9
or 3.10 pipx installs 2.26.0, the last version for them. CentOS Stream 9 has
3.9.

## Install with pipx

Install pipx with the package manager of your system:

| Distribution | Command |
| --- | --- |
| Ubuntu, Debian | `sudo apt install pipx` |
| Arch, Manjaro | `sudo pacman -S python-pipx` |
| Fedora | `sudo dnf install pipx` |
| CentOS | `python3 -m pip install --user pipx` |

Then install pkgmgr as a normal user:

```bash
pipx install kpmx
pipx ensurepath
```

`pipx ensurepath` puts the folder of the command, `~/.local/bin`, on the PATH.
This counts for each terminal you open from then on. Check the result in a new
one:

```bash
pkgmgr --version
```

The package is called `kpmx`. `pip install pkgmgr` installs another project
of somebody else.

| To | Type |
| --- | --- |
| update pkgmgr | `pipx upgrade kpmx` |
| remove it | `pipx uninstall kpmx` |

`pkgmgr update` updates your repositories, not the pkgmgr that pipx installed.

## Install with make

```bash
git clone https://github.com/kevinveenbirkenbach/package-manager.git
cd package-manager
sudo make install
```

This builds a package for your distribution, installs it, sets up Nix and
starts pkgmgr once. The first start loads what pkgmgr needs, so it takes
minutes. The package holds the files that git tracks in the cloned folder, with
your changes to them, and nothing else that lies there.

On Arch it installs nothing from the AUR. `pkgmgr update --system` uses `yay`
when you have installed it, and `pacman` otherwise.

The package only brings files. When the set-up of Nix fails, for example
because its installer cannot be loaded, `make install` names the reason and
fails, but the package is whole and your package manager works as before. Type
the same command again when the reason is gone. Until then `pkgmgr` names this
command and stops. It never sets up Nix itself and never asks for a password.

| To | Type |
| --- | --- |
| update pkgmgr | in the cloned folder `git pull`, then `sudo make install` |
| remove it on Ubuntu or Debian | `sudo apt remove package-manager` |
| remove it on Arch or Manjaro | `sudo pacman -R package-manager` |
| remove it on Fedora or CentOS | `sudo dnf remove package-manager` |

Nix stays, because other programs can use it. Its manual says
[how to remove it](https://nix.dev/manual/nix/latest/installation/uninstall).

## What stays after pkgmgr is removed

Your repositories, the config in `~/.config/pkgmgr`, the links in
`~/.local/bin` and the environments of your Python projects in `~/.venvs` stay.
Delete them by hand if you do not need them. `make uninstall` in the cloned
folder removes what `make setup` has added for your user. Lines of your own in
`~/.bashrc` and `~/.zshrc` stay.

## What is tested where

Every change runs on GitHub before it is merged:

- **A fresh computer with Ubuntu 24.04**: both ways, with the commands of the
  README, and the make way while the installer of Nix cannot be loaded.
- **Containers with Arch, Debian, Ubuntu, Fedora and CentOS**: the make way, as
  root and with a normal user.

GitHub lends no computer with another distribution. What a container does not
have, such as systemd, is therefore tested on Ubuntu only.

## For contributors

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

- `make setup-nix` runs `python3 -m pkgmgr install` with the system Python. It
  creates no venv.
- `make setup-venv` runs `make setup-nix`, then creates the venv
  `~/.venvs/pkgmgr`, installs pkgmgr into it and adds its activation to
  `~/.bashrc` and `~/.zshrc`.
- `make setup` is the same as `make setup-venv`.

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

After activating the venv that `make setup` has made:

```bash
pkgmgr --help
```

## The version of pkgmgr itself

`pkgmgr --version` prints the version of the running pkgmgr. It does not
read the configuration.

`pkgmgr --version --json` prints `{"version": ..., "features": [...]}` for
scripts. A script should check for a feature, not compare version numbers.

`pkgmgr version` reports the versions of a repository instead. See
[version](commands/releases/version.md) and
[ADR 0001](adr/0001-version-semantics.md).
