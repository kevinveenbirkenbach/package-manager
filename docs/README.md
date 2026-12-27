# pkgmgr documentation

Start with the [README](../README.md) for the installation and the five
everyday commands. The pages here hold the details.

`pkgmgr --help` lists every command, and `pkgmgr <command> --help`
describes one, with examples.

## Basics

| Page | Content |
| --- | --- |
| [What pkgmgr is](overview.md) | purpose, features, the workflow it covers, the architecture map |
| [Installation](installation.md) | install with pipx or make, update, remove, what is tested where, run without an installation |
| [Docker images](docker-images.md) | the published images, their tags and when the tags move |
| [Selecting repositories, dry runs and errors](concepts.md) | identifiers, `--all` and the filters, the dry run options, exit codes |

## Commands

Repositories on this machine:

| Page | Commands |
| --- | --- |
| [config](commands/repositories/config.md) | `config show`, `add`, `edit`, `init`, `delete`, `ignore`, `update` |
| [list](commands/repositories/list.md) | `list` |
| [unsaved](commands/repositories/unsaved.md) | `unsaved` |
| [install](commands/repositories/install.md) | `install`, `update`, `deinstall`, `delete` |
| [create](commands/repositories/create.md) | `create` |
| [navigation](commands/repositories/navigation.md) | `path`, `shell`, `explore`, `terminal`, `code` |
| [workspace](commands/repositories/workspace.md) | `workspace open`, `add`, `check`, `locate` |

Tools that run in many repositories:

| Page | Commands |
| --- | --- |
| [git](commands/tools/git.md) | `pull`, `push`, `clone`, `status`, `diff`, `show`, `add`, `commit`, `checkout`, `reset`, `revert`, `rebase` |
| [docker](commands/tools/docker.md) | `start`, `stop`, `build`, `up`, `down`, `exec`, `ps`, `restart` |
| [make](commands/tools/make.md) | `make install`, `make deinstall` |

Branches and worktrees:

| Page | Commands |
| --- | --- |
| [branch](commands/branches/branch.md) | `branch open`, `close`, `drop`, `cleanup`, `purge`, `tree` |
| [worktree](commands/branches/worktree.md) | `worktree up`, `flow`, `cleanup`, `orphans`, the hooks and the merge flow |
| [gc](commands/branches/gc.md) | `gc`, `gc --report`, `gc --risk` |
| [review](commands/branches/review.md) | `review` |

Releases:

| Page | Commands |
| --- | --- |
| [release](commands/releases/release.md) | `release` |
| [publish](commands/releases/publish.md) | `publish` |
| [version](commands/releases/version.md) | `version` |
| [changelog](commands/releases/changelog.md) | `changelog` |
| [mirror](commands/releases/mirror.md) | `mirror list`, `diff`, `check`, `merge`, `setup`, `provision`, `visibility` |
| [archive](commands/releases/archive.md) | `archive` |

GitHub:

| Page | Commands |
| --- | --- |
| [credentials](commands/github/credentials.md) | `credentials github-readonly`, `credentials rotate` |
| [repo](commands/github/repo.md) | `repo configure` |
| [actions](commands/github/actions.md) | `actions pending`, `actions approve` |
| [code-scanning](commands/github/code-scanning.md) | `code-scanning` |

## For contributors

| Page | Content |
| --- | --- |
| [Architecture decisions](adr/) | decisions and their reasons, such as [version semantics](adr/0001-version-semantics.md) |
| [Requirements](requirements/) | requirement files of planned and finished work |
| [TODO](TODO.md) | open ideas |
| [AGENTS.md](../AGENTS.md) | what belongs into pkgmgr and what into the skills repository |
