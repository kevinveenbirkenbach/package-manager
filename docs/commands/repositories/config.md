# config

`pkgmgr config` shows the configuration and changes the user config.

## Where the configuration comes from

pkgmgr merges the configuration from files:

1. The default files: every `*.yml` and `*.yaml` file in
   `~/.config/pkgmgr/` except `config.yaml`. When none of them holds a
   repository or a section `directories`, pkgmgr uses the defaults that ship
   with it. The name of a file, without its ending, becomes a category of its
   repositories.
2. The user config `~/.config/pkgmgr/config.yaml`, merged over the
   defaults. It can add repositories and change fields. It cannot delete a
   repository that a default file defines.

The result has two main parts: `directories` (where repositories, commands and
workspaces live) and `repositories` (one entry per repository).

## Subcommands

| Subcommand | Does | Dry run |
| --- | --- | --- |
| `show` | prints the merged config, or entries of it | reads only |
| `add` | adds repositories to the user config | `--preview`, not with flags |
| `edit` | opens the user config in `nano` | none |
| `init` | adds every directory at the usual place, as ignored | none |
| `delete` | deletes entries from the user config | `--preview` |
| `ignore` | sets or clears the ignore flag of entries | `--preview` |
| `update` | overwrites the default files in `~/.config/pkgmgr/` | none |

### show

```bash
pkgmgr config show
pkgmgr config show mytool
```

Without identifiers, or with `--all`, `show` prints the whole merged
config as YAML. With identifiers it prints those entries of the merged config,
so also an entry that only a default file defines. A name that is not one
repository of the config exits 2. A password inside an address is shown as
`***`. The filters `--category`, `--string` and `--tag`, and `--list`, have no
effect here.

### add

```bash
pkgmgr config add https://github.com/alice/mytool
pkgmgr config add ~/old/* --preview
pkgmgr config add ~/old/*
```

`add` takes one or more addresses and folders. What contains `://` or starts
with `git@` is an address. Anything else is a folder when it exists here, else
`provider/account/name`. `--preview` prints the entries and writes nothing.

A folder stays where it is. pkgmgr reads the address of its remote `origin`
and starts no program that the git config of the folder names. The entry gets
the key `directory`, unless the folder lies where `clone` would put it.

A new entry pins nothing and has no alias. It belongs to `--all` at once, so
`pkgmgr install --all` runs its code. `pkgmgr config ignore NAME --set true`
keeps it out. An entry that the config has already, also one of the default
files, stays as it is. Capital and small letters make no other repository. Only
two entries of one file that differ in them stay two, both with the pins of the
default entry. `add` refuses an address with a password or a token, also behind
a flag, so that none gets into a file.

Later commands such as `pkgmgr pull --all` run git in the folder of an entry,
as you would by hand. The git config and the hooks of that folder take effect
then. Add only folders whose git config you trust.

| Key | When `add` and `clone` write it |
| --- | --- |
| `port` | the SSH address names a port |
| `clone_mode` | the address is an https one; the value is `https` |
| `directory` | the folder lies at another place than the usual one |

With `clone_mode: https`, `install` and `update` clone over https too. Without
the key they use SSH. You can also write `ssh` or `shallow` there. The option
`--clone-mode` wins over the key.

These addresses are refused:

- one with a password or a token, or with a user name other than `git`
- one that is neither https nor SSH, such as `http://` or `file://`
- an https address with a port of its own
- one with spaces, control characters, a `?` or a `#`
- one that names more or less than one account and one repository
- one whose server ends with a dot
- one with a part that is only dots, is `.git` or starts with `-`
- one that the config knows with another port

These folders are left out: a plain file, a folder that is no git repository,
one without a remote `origin` or with an address that is refused, a folder
inside a repository, a bare repository, a linked worktree, and a clone of a
repository that the config knows at another place. The message names the
reason.

| Exit code | Meaning |
| --- | --- |
| 0 | everything you named is in the config now |
| 1 | a folder was left out, the others were added |
| 2 | an address or a name was refused, nothing was added |

#### One entry with flags or questions

```bash
pkgmgr config add --provider github.com --account alice \
  --repository mytool --alias mt
pkgmgr config add
```

With flags the entry is written at once. `--provider`, `--account` and
`--repository` are required: exit code 2 when one is missing, 1 when the
entry exists already. Each of the three is one name: an address there exits 2,
because it may hold a password. Without anything, on a terminal, pkgmgr asks for
each field and for a confirmation. Without a yes nothing is written and the exit
code is 1.

| Flag | Meaning |
| --- | --- |
| `--command` | command the alias runs; left out, pkgmgr looks for it |
| `--no-command` | the repository has no command (writes `command: null`) |
| `--description` | text shown by `pkgmgr list --description` |
| `--replacement` | host and path that an https clone uses instead |
| `--alias` | short name: an identifier and the name of the installed command |
| `--ignore` | mark the entry as ignored |

### edit

`pkgmgr config edit` opens `~/.config/pkgmgr/config.yaml` in `nano` and
creates the directory when it is missing. It exits with the exit code of
`nano`. Without `nano` it prints an error and exits 1.

### init

`pkgmgr config init` scans
`<directories.repositories>/<provider>/<account>/<repository>` and adds an
entry for every directory the config does not know yet. A new entry gets
`ignore: true`. `init` writes no pin and no alias, because the commit of today
is no reason to trust a repository. Clear the flag with
`pkgmgr config ignore <identifier> --set false`.

When the base directory `directories.repositories` does not exist, `init`
changes nothing, prints an error and exits 1.

### delete and ignore

```bash
pkgmgr config delete mytool --preview
pkgmgr config ignore mytool --set true
```

Both need at least one identifier of an entry in the user config; `--all`
is refused. Without one, or when a name matches no entry there or several,
they change nothing and exit 2.

`delete` removes the entries. The working copy on disk and the installed
command stay.

`ignore --set true` marks a repository as ignored. `--all` and the filters
then skip it. It is still selected when its identifier is given.

Both take a lock on the user config while they write, and `--preview`
prints the change without writing.

### update

`pkgmgr config update` copies every `*.yml` and `*.yaml` file of the
installed pkgmgr into `~/.config/pkgmgr/` and overwrites files of the same
name. `config.yaml` is never touched.

## Verified repositories

An entry can pin what a repository has to be: a commit, the GPG keys that may
sign it, or both.

```yaml
repositories:
  - provider: github.com
    account: kevinveenbirkenbach
    repository: package-manager
    verified:
      gpg_keys: ["44D8F11FD62F878E"]
```

`clone`, `install`, `update` and `pull` check the commit they are about to
use. Only a good signature by a pinned key counts. A signature by a subkey
counts for its pinned primary key. A pinned `commit` is the full hash.

When the check fails, they ask. Without a yes they do not use the repository
and exit 1, and `clone`, `install` and `update` keep no new clone of it.
`install` and `update` with `--silent` ask nothing: they skip such a repository
and name it. `--no-verification` skips the check, but it does not replace a
[signed version](#the-newest-signed-state) that is missing.

An entry that pins nothing, for example because `gpg_keys` has no value, fails
the check. Write key ids in quotes, because YAML reads one that holds only
digits as a number.

The default repositories pin the key of their owner. pkgmgr brings its public
key along, and GitHub's, which the default files pinned before. A copy of them
that `pkgmgr config update` wrote keeps the old pins until you run it again.
The public key of every other pin has to be in your own keyring:

```bash
gpg --import KEY.asc
```

### The newest signed state

When an entry pins keys and no commit, the four commands take the newest
signed state of the branch. That is often not its newest commit: a fresh merge
is made by the server, and the owner has not signed it yet. It arrives with the
next release. The output names how many newer commits were left out.

A state counts when a pinned key signed

- the commit itself, or
- an annotated tag that points at it. The name inside the tag has to be the
  name of the tag, and exactly a version, such as `v1.2.0`.

pkgmgr looks at the commits that were the state of the branch. A signed commit
in the middle of a merged branch does not count.

The state never lies behind a version that the branch already contains. When a
merge brings in a higher signed version, as after a release that was finished on
a branch of its own, the commands take that version. It has to contain the state.
It also has to contain every signed version that the branch had before the merge,
such as an urgent repair. When it lacks one of them, the commands take nothing and
name what is missing. The owner then signs a version of the branch as it is.

A checkout that `--no-verification` brought to a newer commit can have commits
that such a version lacks. `pull` then merges nothing and says so.

Without any signed state nothing is checked out, merged or installed. The four
commands ask nothing and exit 1, also with `--silent` and `--no-verification`,
and no new clone stays. Only `clone` leaves a checkout that is there already
alone and exits 0. The message says that a signed version is missing. The owner
has to sign one. The same holds when neither the state nor a higher version
contains the other, and when pkgmgr cannot tell, for example without `gpg`.

Where a signed state exists, `--no-verification` takes the newest commit in its
place.

## A broken config file

When a config file is not valid YAML, every command stops before it does
anything, names the file, the line and the column on stderr, and exits 1.
Only `pkgmgr config edit` still starts, so that you can repair the user config.
Open a default file in an editor of your own.
