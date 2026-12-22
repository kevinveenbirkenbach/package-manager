# Package Manager 🤖📦

![PKGMGR Banner](assets/banner.jpg)

[![GitHub Sponsors](https://img.shields.io/badge/Sponsor-GitHub%20Sponsors-blue?logo=github)](https://github.com/sponsors/kevinveenbirkenbach)
[![Patreon](https://img.shields.io/badge/Support-Patreon-orange?logo=patreon)](https://www.patreon.com/c/kevinveenbirkenbach)
[![Buy Me a Coffee](https://img.shields.io/badge/Buy%20me%20a%20Coffee-Funding-yellow?logo=buymeacoffee)](https://buymeacoffee.com/kevinveenbirkenbach)
[![PayPal](https://img.shields.io/badge/Donate-PayPal-blue?logo=paypal)](https://s.veen.world/paypaldonate)
[![GitHub license](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![GitHub repo size](https://img.shields.io/github/repo-size/kevinveenbirkenbach/package-manager)](https://github.com/kevinveenbirkenbach/package-manager)
[![Mark stable commit](https://github.com/kevinveenbirkenbach/package-manager/actions/workflows/mark-stable.yml/badge.svg)](https://github.com/kevinveenbirkenbach/package-manager/actions/workflows/mark-stable.yml)

[Kevin's Package Manager (PKGMGR)](https://s.veen.world/pkgmgr) manages
many git repositories from one command line.

You describe your repositories once, in a config file. After that one
command clones, installs, updates, pushes or releases a single repository,
a group of them, or all.

pkgmgr runs on Arch, Debian, Ubuntu, Fedora and CentOS. It is written in
Python, uses Nix flakes for builds that do not depend on the distribution,
and runs the tools you already use: Git, Docker and Make.
[What pkgmgr is](docs/overview.md) says more about the purpose.

## Installation

```bash
git clone https://github.com/kevinveenbirkenbach/package-manager.git
cd package-manager
make install
```

`make install` builds the package for your distribution and installs it.
Check the result:

```bash
pkgmgr --version
pkgmgr --help
```

You can also run pkgmgr without an installation, through Nix or in a
Docker container:

```bash
nix run github:kevinveenbirkenbach/package-manager#pkgmgr -- --help
```

[Installation](docs/installation.md) describes the system dependencies,
the setup modes and the virtual environment.
[Docker images](docs/docker-images.md) lists the published images.

## The five everyday commands

`mytool` stands for the identifier of one of your repositories. They are
in `~/.config/pkgmgr/config.yaml`, and `pkgmgr config add` adds one. The
config also holds a default list with the repositories of the author from
the start. [More on the config](docs/commands/config.md).

### 1. list: see your repositories

```bash
pkgmgr list --all
```

Prints every repository of the config that is not marked `ignore`, with
its name and its status, for example whether it is cloned. It only reads.
[More on list](docs/commands/list.md).

### 2. install: get a repository and its command

```bash
pkgmgr install mytool
```

Clones the repository when it is missing, installs it and links its
command. `--preview` prints the steps of a repository that is cloned. For
one that is not cloned yet it shows only the clone and exits 1.
[More on install](docs/commands/install.md).

### 3. update: pull and install again

```bash
pkgmgr update mytool
pkgmgr update --all
```

Runs `git pull` and installs again. A repository that is not on disk yet
is cloned, so `update --all` also clones the default list. One failure
does not stop the others; pkgmgr lists the failures at the end and exits 1.
[More on update](docs/commands/install.md#update).

### 4. push: publish your commits

```bash
pkgmgr push --preview
pkgmgr push
```

Pushes the current branch of the working copy you are in to every push URL
of `origin`. An unsigned newest commit is signed first, which changes its
hash. Commits that a remote already has are never dropped unless you pass
`--rewrite`. [More on push](docs/commands/git.md#push).

### 5. release: version, tag, push and publish

```bash
pkgmgr release patch --preview
pkgmgr release patch
```

Raises the version, adds a changelog entry, commits, creates the tag,
pushes the branch and the tag, and uploads to PyPI when the repository
names a PyPI project. In a terminal pkgmgr shows a dry run and asks before
it does the release. [More on release](docs/commands/release.md).

## Which repositories a command acts on

| You give | The command acts on |
| --- | --- |
| nothing | the repository that holds the current directory |
| `mytool othertool` | exactly these repositories |
| `--all` | every repository of the config that is not marked `ignore` |
| `--string TEXT`, `--category TEXT`, `--tag TEXT` | the repositories that match |

When the selection matches nothing, the command changes nothing and
exits 1. Of several identifiers, a wrong one is only reported on stderr.

## Before a command changes something

Most commands that change something take `--preview`. It prints what
would be run or written and changes nothing. The cleanup commands work the
other way: they only print a plan until you pass `--apply`.

`pkgmgr <command> --help` describes below the usage line what the command
changes and how to preview it. `install`, `update`, `deinstall` and
`delete` have no such text yet. Read [their page](docs/commands/install.md)
first: `delete` removes the whole directory of a repository.

Most errors are printed on stderr, start with `[ERROR]`, name what failed
and say what to do next. The exit code is then not 0.

[Selecting repositories, dry runs and errors](docs/concepts.md) has the
details.

## Documentation

[docs/README.md](docs/README.md) lists every page. The most used ones:

| Topic | Page |
| --- | --- |
| The config and its repositories | [config](docs/commands/config.md) |
| New repositories | [create](docs/commands/create.md) |
| Git in many repositories | [git](docs/commands/git.md) |
| Docker and Compose in many repositories | [docker](docs/commands/docker.md) |
| Mirrors and PyPI | [mirror](docs/commands/mirror.md), [publish](docs/commands/publish.md) |
| Versions and changelogs | [version](docs/commands/version.md), [changelog](docs/commands/changelog.md) |
| Opening repositories in an editor | [navigation](docs/commands/navigation.md) |

## More topics

The sections below were part of this page. Each one now has a page of its
own.

### Worktrees and garbage collection

See [worktree](docs/commands/worktree.md),
[branch](docs/commands/branch.md) and [gc](docs/commands/gc.md).

### Merge flow

See [worktree: merge flow](docs/commands/worktree.md#merge-flow).

### Read-only GitHub tokens

See [credentials](docs/commands/credentials.md#github-readonly).

### Credential rotation

See [credentials: rotate](docs/commands/credentials.md#rotate).

### Workspaces

See [workspace](docs/commands/workspace.md).

### GitHub workflow approvals

See [actions](docs/commands/actions.md).

### Architecture and setup map

See [What pkgmgr is](docs/overview.md#architecture-and-setup-map).

## License

This project is licensed under the MIT License. See the
[LICENSE](LICENSE) file for details.

## Author

Kevin Veen-Birkenbach, <https://www.veen.world>
