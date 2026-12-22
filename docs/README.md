# pkgmgr documentation

Start with the [README](../README.md) for the installation and the five
everyday commands. The pages here hold the details.

`pkgmgr --help` lists every command, and `pkgmgr <command> --help`
describes one, with examples.

## Basics

| Page | Content |
| --- | --- |
| [What pkgmgr is](overview.md) | purpose, features, the workflow it covers, the architecture map |
| [Installation](installation.md) | install with make, setup modes, run through Nix or in a venv |
| [Docker images](docker-images.md) | the published images, their tags and when the tags move |
| [Selecting repositories, dry runs and errors](concepts.md) | identifiers, `--all` and the filters, the dry run options, exit codes |

## Commands

Repositories on this machine:

| Page | Commands |
| --- | --- |
| [config](commands/config.md) | `config show`, `add`, `edit`, `init`, `delete`, `ignore`, `update` |
| [list](commands/list.md) | `list` |
| [install](commands/install.md) | `install`, `update`, `deinstall`, `delete` |
| [create](commands/create.md) | `create` |
| [navigation](commands/navigation.md) | `path`, `shell`, `explore`, `terminal`, `code` |
| [workspace](commands/workspace.md) | `workspace open`, `add`, `check`, `locate` |

Tools that run in many repositories:

| Page | Commands |
| --- | --- |
| [git](commands/git.md) | `pull`, `push`, `clone`, `status`, `diff`, `show`, `add`, `commit`, `checkout`, `reset`, `revert`, `rebase` |
| [docker](commands/docker.md) | `start`, `stop`, `build`, `up`, `down`, `exec`, `ps`, `restart` |
| [make](commands/make.md) | `make install`, `make deinstall` |

Branches and worktrees:

| Page | Commands |
| --- | --- |
| [branch](commands/branch.md) | `branch open`, `close`, `drop`, `cleanup`, `purge`, `tree` |
| [worktree](commands/worktree.md) | `worktree up`, `flow`, `cleanup`, `orphans`, the hooks and the merge flow |
| [gc](commands/gc.md) | `gc`, `gc --report`, `gc --risk` |
| [review](commands/review.md) | `review` |

Releases:

| Page | Commands |
| --- | --- |
| [release](commands/release.md) | `release` |
| [publish](commands/publish.md) | `publish` |
| [version](commands/version.md) | `version` |
| [changelog](commands/changelog.md) | `changelog` |
| [mirror](commands/mirror.md) | `mirror list`, `diff`, `check`, `merge`, `setup`, `provision`, `visibility` |
| [archive](commands/archive.md) | `archive` |

GitHub:

| Page | Commands |
| --- | --- |
| [credentials](commands/credentials.md) | `credentials github-readonly`, `credentials rotate` |
| [repo](commands/repo.md) | `repo configure` |
| [actions](commands/actions.md) | `actions pending`, `actions approve` |
| [code-scanning](commands/code-scanning.md) | `code-scanning` |

## For contributors

| Page | Content |
| --- | --- |
| [Architecture decisions](adr/) | decisions and their reasons, such as [version semantics](adr/0001-version-semantics.md) |
| [Requirements](requirements/) | requirement files of planned and finished work |
| [TODO](TODO.md) | open ideas |
| [AGENTS.md](../AGENTS.md) | what belongs into pkgmgr and what into the skills repository |
