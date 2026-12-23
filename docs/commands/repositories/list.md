# list

`pkgmgr list` prints the repositories of the config with their state. It only
reads.

```bash
pkgmgr list
pkgmgr list --status absent
pkgmgr list mytool --description
```

Without a selection `list` prints every repository that is not marked
`ignore`, wherever you stand. A repository marked `ignore` is shown when you
name it. When nothing matches, it prints `No repositories matched the given
filters.` and exits 0. A name that is not one repository of the config is a
usage error with exit code 2.

The table has the columns identifier, status, categories, tags and
directory. The first one holds the name of the repository. When two
repositories share it, use the alias or `provider/account/repository` to name
one of them.

The status joins what is true for the repository with commas, for example
`present,alias,ignored`:

| Status | Meaning |
| --- | --- |
| `present` or `absent` | the directory exists on disk, or not |
| `alias` or `alias-missing` | the entry has an alias, and its command link exists in the binaries directory, or not |
| `ignored` | the entry is marked `ignore` |

| Option | Meaning |
| --- | --- |
| `--status TEXT` | print only repositories whose status contains the text or matches `/regex/` |
| `--description` | also print a section per repository with provider, account, alias, homepage and description |

See [Selecting repositories](../../concepts.md) for the selection options.
