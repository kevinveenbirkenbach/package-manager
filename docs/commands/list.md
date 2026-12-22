# list

`pkgmgr list` prints the selected repositories with their state. It only
reads.

```bash
pkgmgr list --all
pkgmgr list --all --status absent
pkgmgr list mytool --description
```

Without a selection `list` prints only the repository that holds the
current directory. Everywhere else it prints `No repositories matched the
given filters.` Use `--all` for every repository.

The table has the columns identifier, status, categories, tags and
directory. The status joins what is true for the repository with commas, for
example `present,alias,ignored`:

| Status | Meaning |
| --- | --- |
| `present` or `absent` | the directory exists on disk, or not |
| `alias` or `alias-missing` | the entry has an alias, and its command link exists in the binaries directory, or not |
| `ignored` | the entry is marked `ignore` |

| Option | Meaning |
| --- | --- |
| `--status TEXT` | print only repositories whose status contains the text or matches `/regex/` |
| `--description` | also print a section per repository with provider, account, alias, homepage and description |

See [Selecting repositories](../concepts.md) for the selection options.
