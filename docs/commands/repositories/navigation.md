# path, shell, explore, terminal, code

These commands take you to the selected repositories or run something in
them. None of them changes a repository by itself. Each one exits 1 when no
repository is selected.

## path

```bash
pkgmgr path mytool
cd "$(pkgmgr path mytool)"
```

`path` prints the directory of each selected repository, one per line. It
prints nothing else on stdout, so a script can use the output. When no
repository is selected, stdout stays empty.

## shell

```bash
pkgmgr shell mytool -c git log -1
pkgmgr shell --all --preview -c make test
pkgmgr shell --all -c 'git status --short | head -5'
```

`shell` runs one command in the directory of each selected repository. `-c` is
required and must come last: everything after it is the command.

- One quoted word is a line for the shell. Use this form for a pipe, a
  redirection or `&&`.
- Several words are one program with its arguments. Each argument arrives as
  you typed it.

The first command that fails stops the run with its exit code, and so does a
repository that is not cloned, with exit code 1. `--preview` prints the
command for each repository instead of running it.

## explore and terminal

`pkgmgr explore` opens each selected repository in the Nautilus file
manager. `pkgmgr terminal` opens each one in a new GNOME Terminal tab.
Both need a desktop session. `--preview` prints the command for each
repository and opens nothing.

## code

`pkgmgr code` opens the selected repositories in one VS Code workspace. It
is the same command as `pkgmgr workspace open`; see
[workspace](workspace.md).
