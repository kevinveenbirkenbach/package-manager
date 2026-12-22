# archive

`pkgmgr archive` moves finished requirement files into the archive section
of a README and deletes them.

```bash
pkgmgr archive --dry-run
pkgmgr archive
pkgmgr archive docs/requirements --readme docs/requirements/README.md
```

It walks the directory for Markdown files named `NNN-topic.md`. A file
with no unchecked `- [ ]` item is added to the `## Archive` section of the
README, and the file is then deleted. A file with an unchecked item is
skipped.

| Argument | Meaning |
| --- | --- |
| `directory` | directory to scan; default `docs/requirements` under the current directory |
| `--readme README` | the README that holds the `## Archive` section; default `<directory>/README.md` |
| `--dry-run` | print the planned changes, write and delete nothing |
| `--include-template` | also archive and delete `000-template.md` |

`archive` takes no repository identifier. It works on the directory you
give it.
