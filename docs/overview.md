# What pkgmgr is

Kevin's Package Manager (PKGMGR) manages many git repositories from one
command line. It is a package manager and workflow tool for several Linux
distributions: Arch, Debian, Ubuntu, Fedora and CentOS. It helps to develop,
package, release and manage projects on all of them. The short link to the
project is <https://s.veen.world/pkgmgr>.

pkgmgr is written in Python. It uses Nix flakes for builds and tools that
do not depend on the distribution. On top of that its command line runs
common developer tools such as Git, Docker and Make, and joins them into
workflows that can be repeated.

## Why pkgmgr

Package managers such as `apt`, `pacman` or `dnf` serve one operating
system. pkgmgr serves your repositories and their life cycle instead. It has
one configuration for all repositories and one command line to work with
them. Its Nix base keeps the tools the same on every distribution.

The package manager of the distribution is still used where it fits. pkgmgr
coordinates the development, build and release steps around it.

pkgmgr also publishes Docker images. They contain the whole pkgmgr tool
chain and can serve as the same base system on every machine, in every
pipeline and for every team. [Infinito.Nexus](https://s.infinito.nexus/code)
uses them to keep complex systems independent of the distribution and
reproducible. See [Docker images](docker-images.md).

## What it does

pkgmgr manages several repositories from one configuration. The
configuration is merged from files: every `*.yml` and `*.yaml` file in
`~/.config/pkgmgr/` except `config.yaml`, or the defaults that ship with
pkgmgr when there is none, and then the user config
`~/.config/pkgmgr/config.yaml` on top. See [config](commands/repositories/config.md).

pkgmgr runs release pipelines for several distributions with Nix flakes,
Python build metadata and the package formats of Arch, Debian and RPM. It
also reads Ansible Galaxy metadata.

Everything runs through the `pkgmgr` command, which behaves the same on
every supported distribution. It covers repository management, Git
operations, Docker and Compose, and the version, release and changelog
steps. Many commands have a dry run that shows the actions before they
run. See [Selecting repositories, dry runs and errors](concepts.md).

## A whole workflow

pkgmgr is more than a helper around Git commands. With its release and
version commands it can carry a project through these steps:

1. Clone and mirror repositories.
2. Run tests and builds through `make` or Nix.
3. Raise versions, update changelogs and set tags.
4. Build the packages of each distribution.
5. Keep all mirrors and working copies in sync.

## Architecture and setup map

The diagram shows the package structure of pkgmgr, the installers in their
layers (operating system, foundation, Python, Makefile) and the setup
controller that decides which layer a system uses.

![PKGMGR Architecture](../assets/map.png)

The diagram shows the state of 12 December 2025. The current version is at
<https://s.veen.world/pkgmgrmp>.

## Agents and skills

pkgmgr holds code that an operator can run without an agent. The
[agent skills](https://github.com/kevinveenbirkenbach/skills) wrap its
commands. [AGENTS.md](../AGENTS.md) describes the split.

These skills come with pkgmgr itself, in `src/pkgmgr/skills/`. The first two are
for people who do not read its code:

| Skill | For |
| --- | --- |
| `kvb-pkgmgr-install-refused` | what a refusal means, and the one next step |
| `kvb-pkgmgr-pin-key` | an entry that takes only what the owner signed |
| `kvb-pkgmgr-gc` | merged branches and worktrees, and cleanups by risk |
| `kvb-pkgmgr-branch-cleanup` | merged branches outside worktrees |
| `kvb-pkgmgr-worktree-cleanup` | merged or pushed clean worktrees |
| `kvb-pkgmgr-worktree-orphans` | abandoned branches and worktrees |
| `kvb-pkgmgr-worktree-up` | a branch in a worktree of its own |
