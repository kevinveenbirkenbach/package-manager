# install, update, deinstall, delete

These four commands put the commands of repositories onto the machine and
take them off again.

| Command | Changes | Dry run |
| --- | --- | --- |
| `install` | clones a missing repository, installs it, links its command | `--preview` |
| `update` | runs `git pull`, then `install` | `--preview` |
| `deinstall` | removes the command link and runs `make deinstall` | `--preview`, after the question |
| `delete` | deletes the whole repository directory from disk | `--preview`, after the question |

An identifier or filter that matches nothing is an error with exit code 1
for all four. Without a selection, outside every configured repository,
they print a warning on stderr, do nothing and exit 0.

## install

```bash
pkgmgr install mytool
pkgmgr install --all --preview
```

For each selected repository `install` clones it when its directory is
missing, compares it with the `verified` entry of its config, and then
installs it. Six installers exist, in this order of preference: Makefile,
Arch PKGBUILD, Debian control, RPM spec, Nix flake and Python.

| Option | Meaning |
| --- | --- |
| `--update` | run the installers again although the command is installed already |
| `--clone-mode ssh\|https\|shallow` | how a missing repository is cloned; default `ssh` |
| `--no-verification` | skip the comparison with the `verified` entry |
| `--quiet` | leave out warnings and info messages |
| `--silent` | go on with the other repositories when one fails, and report the failure as a warning |
| `--dependencies` | has no effect: no installer reads it |

A dry run of a repository that is not cloned yet shows only the clone
step. The install steps need the working copy, so the dry run then
reports an error and exits 1. It also creates the parent directory of the
working copy.

## update

```bash
pkgmgr update --all
pkgmgr update mytool --system
```

`update` pulls each selected repository and installs it again. A
repository that is not on disk yet is cloned by the install step, so
`update --all` clones every repository of the config that is missing, the
default list included.

A repository that fails does not stop the others. At the end pkgmgr lists
the failures and exits 1, unless `--silent` is given. `--quiet` also
leaves out that list.

`--system` also runs the update commands of the operating system after
the repositories. It runs only when every repository succeeded or
`--silent` is given. An identifier or filter that matches nothing stops
the command before the system update.

## deinstall

```bash
pkgmgr deinstall mytool
```

`deinstall` asks `Are you sure you want to delete link ...`, and on `y`
removes the command link of the repository from the binaries directory.
The repository directory stays.

When the repository has a Makefile, pkgmgr then runs `make deinstall` in
it. This step does not depend on the answer: it also runs after `n`.

With `--preview` the question is still asked. pkgmgr then prints the link
and the `make` command and changes nothing.

## delete

```bash
pkgmgr delete mytool
```

`delete` asks `Are you sure you want to delete directory ...`, and on `y`
removes the whole directory of the repository from disk, with every
uncommitted change and every commit that is not pushed. The config entry
stays, so `pkgmgr install` can clone it again.

With `--preview` the question is still asked. After `y` pkgmgr prints what
it would delete and deletes nothing.

The help line of `delete` in pkgmgr itself still reads "Delete
repository/repositories alias links to executables". That line is wrong:
`deinstall` removes the links, `delete` removes the directory.
