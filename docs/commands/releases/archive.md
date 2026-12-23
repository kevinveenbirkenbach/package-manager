# archive

`pkgmgr archive` moves finished requirement files into the archive section
of a README and deletes them.

```bash
pkgmgr archive --dry-run
pkgmgr archive
pkgmgr archive docs/requirements --readme docs/requirements/README.md
```

It reads the Markdown files named `NNN-topic.md` in the directory, without its
subdirectories. For a file with no unchecked `[ ]` item it adds the title, the
H1 heading, to the `## Archive` section of the README and deletes the file.

These files stay and are named in the output:

- a file with an unchecked item, also in a numbered list or a quote
- a finished file without an H1 heading, because nothing could be archived for
  it

| Argument | Meaning |
| --- | --- |
| `directory` | directory to scan; default `docs/requirements` under the current directory |
| `--readme README` | the README that holds the `## Archive` section; it must exist; default `<directory>/README.md` |
| `--dry-run` | print the planned changes, write and delete nothing |
| `--include-template` | also archive and delete `000-template.md` |

`archive` takes no repository identifier. The directory must lie in the git
repository of the current directory, and no part of its path below the top
directory may be a symbolic link. Only a README you name with `--readme` may be
a link or lie elsewhere. Otherwise `archive` changes nothing and exits 1.
