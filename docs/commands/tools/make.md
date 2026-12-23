# make

`pkgmgr make` runs `make install` or `make deinstall` in each selected
repository.

```bash
pkgmgr make install --preview mytool
pkgmgr make install --all
pkgmgr make deinstall --all --preview
pkgmgr make install --string mytool -a PREFIX=/usr/local
```

A repository whose directory is missing is skipped; when you named it, pkgmgr
exits 1. When a run fails the others still run, and pkgmgr exits with the
highest exit code.

## Where names and options go

Identifiers and options stand behind `install` or `deinstall`:

```text
pkgmgr make install [options] [identifiers]
pkgmgr make deinstall [options] [identifiers]
```

Without an identifier, `--all` or a filter, the command runs in the
repository that holds the current directory. When nothing is selected it
exits 1 and runs nothing.

`--preview` prints each `make` call and runs nothing.

Everything after `-a` goes to `make`, word by word as you typed it.
