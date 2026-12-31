# Nix Bootstrap (package-manager)

This directory contains the **Nix initialization and bootstrap logic** used by
*package-manager* to ensure the `nix` command is available on supported systems
(host machines and CI containers).

*scripts/installation/package.sh* calls it after it has installed the package.
The package itself only brings files: neither its scriptlets nor the command
`pkgmgr` set up Nix.

---

## Entry Point

- *scripts/nix/init.sh*  
  Main bootstrap script. It:
  - checks whether `nix` is already available
  - adjusts `PATH` for common Nix locations
  - installs Nix when missing (daemon install on systemd hosts, single-user in
    containers)
  - ensures predictable `nix` availability via symlinks (without overwriting
    distro-managed paths)
  - validates that `nix` is usable at the end (CI-safe)

---

## Library Layout

The entry point sources small, focused modules from *scripts/nix/lib/*:

- *bootstrap_config.sh*: configuration defaults (installer URL of a fixed Nix
  release with its SHA-256 checksum, retry timing). `NIX_INSTALL_URL` may name a
  mirror of the same file; for another Nix release change both here, Nix
  publishes the checksum beside each installer as *install.sha256*
- *detect.sh*: container detection helpers
- *path.sh*: PATH adjustments and `nix` binary resolution helpers
- *symlinks.sh*: user/global symlink helpers for stable `nix` discovery
- *users.sh*: build group/users and container ownership/perms helpers
- *install.sh*: installer download + retry logic, checksum check and execution
  helpers. With `PKGMGR_BUILDS_IMAGE` set the installer adds no channel of
  nixpkgs: pkgmgr reads none, and an image would keep its half gigabyte

The command `pkgmgr` itself sources *retry_403.sh*. It starts Nix again when GitHub
limits its API, and up to three times when the connection of a download, for example
from a binary cache, times out or breaks off. Every other error of Nix, such as a
failed build, ends the command at once.

Each library file includes a simple guard to prevent double-sourcing.

---

## When It Runs

`sudo make install` runs it on each supported distribution, each time. When it
fails, the package stays installed and whole, and the same command repeats the
set-up.

---

## Notes / Design Goals

- **Cross-distro compatibility:** supports common Linux layouts (including Arch
  placing `nix` in */usr/sbin*).
- **Non-destructive behavior:** avoids overwriting distro-managed `nix`
  binaries.
- **CI robustness:** retry logic for downloads and a final `nix` availability
  check.
- **Container-safe defaults:** single-user install as a dedicated `nix` user
  when running as root in containers.
