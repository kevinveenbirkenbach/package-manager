# Selecting repositories, dry runs and errors

Most pkgmgr commands act on one or more repositories from the config. This
page explains how a command picks them, how to see what it would change, and
what happens when it fails. The command pages listed in the
[index](README.md) refer to it.

## Identifiers

A repository is named by its identifier. Three forms are accepted:

- `provider/account/repository`, for example `github.com/alice/mytool`
- the repository name alone, when only one repository in the config has it
- the alias of the repository

`pkgmgr list --all` prints the name of every repository that is not marked
`ignore`. Its DIR column normally ends in `provider/account/repository`.
When two repositories share a name, the name alone is not accepted: use
the long form or the alias.

## Which repositories a command selects

| You give | The command acts on |
| --- | --- |
| nothing | the repository whose directory holds the current directory |
| identifiers | exactly these repositories, also ones marked `ignore` |
| `--all` | every repository in the config that is not marked `ignore` |
| `--string TEXT` | repositories whose provider, account, repository, alias, description or directory matches |
| `--category TEXT ...` | repositories whose category matches every pattern |
| `--tag TEXT` | repositories with a tag that matches; repeat it and every pattern must match |

A pattern matches when the value contains the text. Write `/regex/` to match
a regular expression. Case is ignored.

Filters can be combined with each other and with identifiers. A repository
must then pass every one of them.

The commands that run git, docker or docker compose take `--string` and
`--category`, but have no `--tag`.

When identifiers, filters or `--all` select nothing, the command changes
nothing, prints the reason on stderr and exits with code 1. This also
holds when the only identifier has a typing error. Of several identifiers,
one that matches nothing is reported on stderr, and the command runs for
the others.

Without any of them, outside every configured repository, most commands
fail in the same way. Four only warn on stderr and exit 0: `install`,
`update`, `deinstall` and `delete`. The setup scripts of pkgmgr run
`pkgmgr install` in such a directory. `list` prints that nothing matched
and exits 0, whatever was given.

## Dry runs

Look at the dry run of a command before it changes something. Three option
names exist, and the help of each command names its own:

| Option | Used by | Meaning |
| --- | --- | --- |
| `--preview` | most commands | print what would be run or written, change nothing |
| `--dry-run` | `workspace add`, `repo configure`, `archive` | the same |
| `--apply` | `gc`, `worktree cleanup`, `branch cleanup` | without it only a plan is printed |

Some commands have no dry run: `explore`, `terminal`, `code`,
`workspace open`, `config edit`, `config init` and `config update`. They
accept `--preview` where the shared options add it, and ignore it.

`pkgmgr delete` and `pkgmgr deinstall` ask their question first and honour
`--preview` only after the answer.

## Shared options

`-a` or `--args` passes everything after it to the tool a command runs, so
it must come last. Only the git, docker and make commands read it.

`--list` prints the selected repositories and stops. Only `pkgmgr release`
honours it. Every other command accepts and ignores it.

## Errors and exit codes

Most errors are printed on stderr and start with `[ERROR]`. The message
names the command and, where one is known, the repository, and says what
to do next. It can span several lines, for example when it quotes git. A
refusal or a failed tool does not print a Python traceback. A traceback
means a bug in pkgmgr.

Two kinds of errors look different. A usage error has the form of the
argument parser: the usage line and then `pkgmgr: error:`. The commands
that run git, docker or make in several repositories print their failures
and a summary on stdout.

| Exit code | Meaning |
| --- | --- |
| 0 | the command ran and reported no failure |
| 1 | the command failed or refused, or nothing was selected |
| 2 | usage error: a wrong or missing argument |
| 130 | interrupted with Ctrl-C |

Some commands define more precise codes. Their pages list them.

Exit code 0 does not always mean that every selected repository was
handled:

- The git, docker and make commands skip a repository whose directory is
  missing and print a line about it.
- `clone` reports a failed clone as a warning and goes on.
- `config init` prints an error and exits 0 when the base directory is
  missing.

A command that asks a question needs a terminal. When the input is closed it
stops with an error. To answer every question with yes, pipe the answers in:

```bash
yes | pkgmgr deinstall mytool
```

`yes` answers every question, also the one before `pkgmgr delete` removes
a directory and the one after a failed verification. Use it only for a
command whose questions you know.

## Output for scripts

Commands that other tools read print JSON with `--json`:
`pkgmgr --version --json`, `worktree flow`, `worktree up`, the cleanup
commands, `branch tree`, `credentials rotate list` and `actions pending`.
`pkgmgr path` prints one directory per line on stdout and everything else
on stderr.
