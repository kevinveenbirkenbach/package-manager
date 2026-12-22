# path, shell, explore, terminal, code

These commands take you to the selected repositories or run something in
them. None of them changes a repository by itself.

## path

```bash
pkgmgr path mytool
cd "$(pkgmgr path mytool)"
```

`path` prints the directory of each selected repository, one per line. It
prints nothing else on stdout, so a script can use the output. When no
repository is selected it exits 1 and stdout stays empty.

## shell

```bash
pkgmgr shell mytool -c git log -1
pkgmgr shell --all --preview -c make test
pkgmgr shell --all -c 'git status --short | head -5'
```

`shell` runs one shell command in the directory of each selected
repository. `-c` is required and must come last: everything after it is
the command. Quote the command when it holds a pipe or a redirection, so
that your own shell passes it on unchanged.

The first command that fails stops the run with its exit code. `--preview`
prints the command for each repository instead of running it.

## explore and terminal

`pkgmgr explore` opens each selected repository in the Nautilus file
manager. `pkgmgr terminal` opens each one in a new GNOME Terminal tab.
Both need a desktop session and have no dry run.

## code

`pkgmgr code` opens the selected repositories in one VS Code workspace. It
is the same command as `pkgmgr workspace open`; see
[workspace](workspace.md).
