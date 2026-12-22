# config

`pkgmgr config` shows the configuration and changes the user config.

## Where the configuration comes from

pkgmgr merges the configuration from files:

1. The default files: every `*.yml` and `*.yaml` file in
   `~/.config/pkgmgr/` except `config.yaml`. When that directory holds
   none, pkgmgr uses the defaults that ship with it. The name of a file,
   without its ending, becomes a category of its repositories.
2. The user config `~/.config/pkgmgr/config.yaml`, merged over the
   defaults. It can add repositories and change fields. It cannot delete a
   repository that a default file defines.

The result has two parts: `directories` (where repositories, commands and
workspaces live) and `repositories` (one entry per repository).

## Subcommands

| Subcommand | Does | Dry run |
| --- | --- | --- |
| `show` | prints the merged config, or entries of the user config | reads only |
| `add` | adds one repository entry to the user config | none |
| `edit` | opens the user config in `nano` | none |
| `init` | adds every working copy found on disk, marked as ignored | none |
| `delete` | deletes entries from the user config | `--preview` |
| `ignore` | sets or clears the ignore flag of entries | `--preview` |
| `update` | overwrites the default files in `~/.config/pkgmgr/` | none |

### show

```bash
pkgmgr config show
pkgmgr config show mytool
```

Without identifiers, or with `--all`, `show` prints the whole merged
config as YAML. With identifiers it prints those entries as the user config
holds them. For an entry that only a default file defines it prints a
warning on stderr and no entry, with exit code 0. When no identifier
matches a repository of the config, the command exits 1. The filters
`--category`, `--string` and `--tag` have no effect here.

### add

```bash
pkgmgr config add --provider github.com --account alice \
  --repository mytool --alias mt
pkgmgr config add
```

With flags the entry is written at once. `--provider`, `--account` and
`--repository` are required: exit code 2 when one is missing, 1 when the
entry exists already. Without flags, on a terminal, pkgmgr asks for each
field and for a confirmation.

| Flag | Meaning |
| --- | --- |
| `--command` | command the alias runs; left out, pkgmgr looks for it in the repository |
| `--no-command` | the repository has no command (writes `command: null`) |
| `--description` | text shown by `pkgmgr list --description` |
| `--replacement` | host and path that an https clone uses instead of `provider/account/repository` |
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
`ignore: true`, a generated alias and the current commit as verified
commit. Clear the flag with `pkgmgr config ignore <identifier> --set false`.

### delete and ignore

```bash
pkgmgr config delete mytool --preview
pkgmgr config ignore mytool --set true
```

Both need at least one identifier of an entry in the user config. `--all`
is refused with exit code 2. They exit 1 when no entry matches.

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

## A broken user config

When a config file is not valid YAML, every command stops before it does
anything, names the file, the line and the column on stderr, and exits 1.
This includes `pkgmgr config edit`, so open the file in an editor of your
own to repair it.
