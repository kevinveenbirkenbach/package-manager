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

On Ubuntu, in less than a minute:

```bash
sudo apt update
sudo apt install -y pipx
pipx install kpmx
pipx ensurepath
# open a new terminal
pkgmgr --version
```

Only pipx itself needs root. The package is called `kpmx`: `pkgmgr` on PyPI
is another project of somebody else. pkgmgr calls `git`, and `gpg` to check
signatures. `sudo apt install git gpg` brings them when they are missing.

The second way builds a package for your distribution and sets up Nix, which
that package runs through. It needs root and takes several minutes:

```bash
git clone https://github.com/kevinveenbirkenbach/package-manager.git
cd package-manager
sudo make install
```

One of the two ways is enough. You can also run pkgmgr without an
installation, through Nix or in a Docker container:

```bash
nix run github:kevinveenbirkenbach/package-manager#pkgmgr -- --help
```

[Installation](docs/installation.md) has pipx for other distributions, and
says how to update and how to remove pkgmgr.
[Docker images](docs/docker-images.md) lists the published images.

## The five everyday commands

Give pkgmgr your first repository by its address. This clones it and adds it
to your config `~/.config/pkgmgr/config.yaml`. The second line adds clones
that you have already, and they stay where they are:

```bash
pkgmgr clone https://github.com/octocat/Spoon-Knife
pkgmgr config add ~/old/*
```

Look at a new repository before you install it, because `install` and
`--all` run its code. `mytool` stands for the name of one of your
repositories. The config also holds a default list with the repositories of
the author from the start.
[More on the config](docs/commands/repositories/config.md).

### 1. list: see your repositories

```bash
pkgmgr list
```

Prints every repository of the config that is not marked `ignore`, with
its name and its status, for example whether it is cloned. It only reads.
[More on list](docs/commands/repositories/list.md).

### 2. install: get a repository and its command

```bash
pkgmgr install mytool
```

Clones the repository when it is missing, installs it and links its
command. A repository whose config entry pins a commit or a signing key is
checked first. `--preview` prints the steps of a repository that is cloned.
For one that is not cloned yet it shows only the clone and exits 1.
[More on install](docs/commands/repositories/install.md).

### 3. update: pull and install again

```bash
pkgmgr update mytool
pkgmgr update --all
```

Pulls and installs again. A repository that is not on disk yet
is cloned, so `update --all` also clones the default list. One failure
does not stop the others; pkgmgr lists the failures at the end and exits 1.
[More on update](docs/commands/repositories/install.md#update).

### 4. push: publish your commits

```bash
pkgmgr push --preview
pkgmgr push
```

Pushes the current branch of the working copy you are in to every push URL
of its remote. That is the remote git is set to push to, else the one of the
upstream, else `origin`. An unsigned newest commit of yours is signed first,
which changes its hash. Commits that a remote already has are never dropped
unless you pass `--rewrite`. Tags stay local. [More on push](docs/commands/tools/git.md#push).

### 5. release: version, tag, push and publish

```bash
pkgmgr release patch --preview
pkgmgr release patch
```

Raises the version, adds a changelog entry, commits, creates the tag,
pushes the branch and the tag, and uploads to PyPI when the repository
names a PyPI project. In a terminal pkgmgr shows a dry run and asks before
it does the release. Where the main branch changes only through pull
requests, `pkgmgr release patch --prepare` and `pkgmgr release --finish`
do it in two steps. [More on release](docs/commands/releases/release.md).

## Which repositories a command acts on

| You give | The command acts on |
| --- | --- |
| nothing | the repository that holds the current directory; `list` shows all |
| `mytool othertool` | exactly these repositories |
| `--all` | every repository of the config that is not marked `ignore` |
| `--string`, `--category`, `--tag` with a text | the repositories that match |

A name that matches no repository, or several, stops the command with exit
code 2 before it does anything. When a filter matches nothing, the command
changes nothing and exits 1; only `list` exits 0.

## Before a command changes something

Most commands that change something take `--preview`. It prints what
would be run or written and changes nothing. The cleanup commands work the
other way: they only print a plan until you pass `--apply`.

`pkgmgr <command> --help` says what a command changes and names its options.
`pkgmgr delete` removes the whole directory of a repository. It refuses one
that holds work found nowhere else;
[its page](docs/commands/repositories/install.md#delete) says what counts.

Most errors are printed on stderr, start with `[ERROR]`, name what failed
and say what to do next. The exit code is then not 0.

[Selecting repositories, dry runs and errors](docs/concepts.md) has the
details.

## Documentation

[docs/README.md](docs/README.md) lists every page. The most used ones:

| Topic | Page |
| --- | --- |
| The config and its repositories | [config](docs/commands/repositories/config.md) |
| Verified repositories | [config: verified repositories](docs/commands/repositories/config.md#verified-repositories) |
| New repositories | [create](docs/commands/repositories/create.md) |
| Git in many repositories | [git](docs/commands/tools/git.md) |
| Docker and Compose in many repositories | [docker](docs/commands/tools/docker.md) |
| Branches and worktrees | [branch](docs/commands/branches/branch.md), [worktree](docs/commands/branches/worktree.md) |
| Merge flow of a worktree | [worktree: merge flow](docs/commands/branches/worktree.md#merge-flow) |
| Cleaning up, and what always stays | [gc](docs/commands/branches/gc.md), [what a cleanup keeps](docs/commands/branches/worktree.md#what-a-cleanup-keeps) |
| Mirrors and PyPI | [mirror](docs/commands/releases/mirror.md), [publish](docs/commands/releases/publish.md) |
| Versions and changelogs | [version](docs/commands/releases/version.md), [changelog](docs/commands/releases/changelog.md) |
| Access tokens | [credentials: access tokens](docs/commands/github/credentials.md#access-tokens) |
| Read-only GitHub tokens, replacing credentials | [github-readonly](docs/commands/github/credentials.md#github-readonly), [rotate](docs/commands/github/credentials.md#rotate) |
| GitHub settings from a file, workflow approvals | [repo](docs/commands/github/repo.md), [actions](docs/commands/github/actions.md) |
| Opening repositories in an editor | [navigation](docs/commands/repositories/navigation.md), [workspace](docs/commands/repositories/workspace.md) |
| Architecture | [architecture and setup map](docs/overview.md#architecture-and-setup-map) |

## License

This project is licensed under the MIT License. See the
[LICENSE](LICENSE) file for details.

## Author

Kevin Veen-Birkenbach, <https://www.veen.world>
