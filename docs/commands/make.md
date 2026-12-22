# make

`pkgmgr make` runs `make install` or `make deinstall` in each selected
repository.

```bash
pkgmgr make install --preview
pkgmgr make install --string mytool
pkgmgr make deinstall --all --preview
pkgmgr make install -a PREFIX=/usr/local
```

A repository whose directory is missing is skipped. When a run fails the
others still run, and pkgmgr exits with the highest exit code.

## Where the options go

Put every option after `install` or `deinstall`.

An identifier cannot be given. Before the subcommand it is dropped, and
after it argparse reports a usage error. Select with `--all`, `--string`,
`--category` or `--tag` after the subcommand, or run the command inside
the repository.

`--preview` works before and after the subcommand. The other selection
options are dropped when they stand before it.

Everything after `-a` goes to `make`.
