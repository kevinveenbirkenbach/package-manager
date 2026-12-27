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

`pkgmgr list` prints the name of every repository that is not marked
`ignore`. Its DIR column normally ends in `provider/account/repository`.

A name that matches no repository, or several, is a usage error. The command
names every such identifier on stderr, does nothing at all and exits 2, also
when the other identifiers are right. Use the long form or the alias when two
repositories share a name.

## Which repositories a command selects

| You give | The command acts on |
| --- | --- |
| nothing | the repository whose directory holds the current directory; `list` and `unsaved` show all |
| identifiers | exactly these repositories, also ones marked `ignore` |
| `--all` | every repository in the config that is not marked `ignore` |
| `--string TEXT` | repositories whose provider, account, repository, alias, description or directory matches |
| `--category TEXT ...` | repositories whose category matches every pattern |
| `--tag TEXT` | repositories with a tag that matches; repeat it and every pattern must match |

[`unsaved`](commands/repositories/unsaved.md) looks at entries marked `ignore`
in every case, also with `--all` and with a filter.

A pattern matches when the value contains the text. Write `/regex/` to match
a regular expression. Case is ignored.

Filters can be combined with each other and with identifiers. A repository
must then pass every one of them.

The commands that run git, docker or docker compose take `--string` and
`--category`, but have no `--tag`.

When a filter or `--all` selects nothing, the command changes nothing, prints
the reason on stderr and exits with code 1. Only `list` exits 0 then.

Without any selection, outside every configured repository, most commands
fail in the same way. `install`, `update`, `deinstall` and `delete` only warn
on stderr and exit 0, because the setup scripts of pkgmgr run
`pkgmgr install` in such a directory. `version` prints the version of pkgmgr
itself.

## Working copies inside a repository

A worktree or a clone can lie inside the directory of a repository, for
example under `.worktrees/`. Without an identifier, the git and docker
commands, `make`, `shell`, `version`, `changelog`, `release` and `publish` act
on that inner working copy, not on the one around it.

When git no longer knows a worktree you stand in, these commands stop with
exit code 1. They would act on the repository around it otherwise. `push`
always acts on the working copy around the current directory, also when that is
in no config.

A command that works in the directory of a repository, such as `pull`, `make`
or `release`, fails when a repository you named is not cloned. Under `--all`
or a filter it is skipped with a line. `delete`, `deinstall` and `version` do
not need the directory.

A relative `directory` in a config entry counts from the current directory.

## Dry runs

Look at the dry run of a command before it changes something. Three option
names exist, and the help of each command names its own:

| Option | Used by | Meaning |
| --- | --- | --- |
| `--preview` | most commands | print what would be run or written, change nothing |
| `--dry-run` | `workspace add`, `repo configure`, `archive` | the same |
| `--apply` | `gc`, `worktree cleanup`, `branch cleanup` | without it only a plan is printed |

These commands have no dry run: `config add` with flags or questions,
`config edit`, `config init`, `config update`, `worktree up`, `worktree flow`,
`branch open`, `credentials rotate` and `credentials github-readonly setup`.
`branch close`, `branch drop`, `branch purge` and `actions approve` ask
first instead.

`pkgmgr delete` and `pkgmgr deinstall` ask their question first and honour
`--preview` only after the answer. `gc --risk` with `--pick` acts at once,
without `--apply`.

## Shared options

`-a` or `--args` passes everything after it to the tool a command runs, so
it must come last. Each word arrives as you typed it; no shell reads it a
second time. Only the git, docker and make commands read it.

`--list` prints the repositories the command would act on, with their
directories, and stops. It works for every command that selects repositories
as described above. `config delete` and `config ignore` treat it like
`--preview`, and `config show` ignores it.

## Errors and exit codes

Most errors are printed on stderr and start with `[ERROR]`. The message
names the command and, where one is known, the repository, and says what
to do next. It can span several lines, for example when it quotes git. A
refusal or a failed tool does not print a Python traceback. A traceback
means a bug in pkgmgr.

Two kinds of errors look different. A usage error of an option has the form
of the argument parser: the usage line and then `pkgmgr: error:`. The commands
that run git, docker or make in several repositories print their failures on
stdout, most of them with a summary at the end.

| Exit code | Meaning |
| --- | --- |
| 0 | the command ran and reported no failure |
| 1 | the command failed or refused, you answered a question with no, or a filter selected nothing |
| 2 | usage error: a wrong or missing argument, or a name that is not one repository |
| 130 | interrupted with Ctrl-C |

A git, docker or make command exits with the highest exit code of its runs;
`pull`, `push` and `clone` exit 1. `shell` stops at the first repository that
fails and exits with that code. A tool that a signal ended counts as 128 plus
the number of the signal. Some commands define more precise codes. Their pages
list them.

Exit code 0 does not always mean that every selected repository was
handled:

- Under `--all` or a filter, the git, docker and make commands skip a
  repository whose directory is missing and print a line about it.
- `install` and `update` with `--silent` exit 0 although a repository failed.

A yes-or-no question that gets no answer, for example because the input is
closed, counts as no. A question for a value, such as a name, stops the
command with an error then. To answer every question with yes, pipe the
answers in:

```bash
yes | pkgmgr deinstall mytool
```

`yes` answers every question, also the one before `pkgmgr delete` removes
a directory and the one after a failed verification. Use it only for a
command whose questions you know.

## Output for scripts

Commands that other tools read print JSON with `--json`:
`pkgmgr --version --json`, `worktree flow`, `worktree up`, the cleanup
commands, `credentials rotate list`, `actions pending` and `unsaved`.
`branch tree` prints JSON without an option.
`pkgmgr path` prints one directory per line on stdout and everything else
on stderr.

Where pkgmgr prints an address, it shows a password inside it as `***`. What
git and other tools print passes through as it is.
