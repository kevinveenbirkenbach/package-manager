# install, update, deinstall, delete

These four commands put the commands of repositories onto the machine and
take them off again.

| Command | Changes | Dry run |
| --- | --- | --- |
| `install` | clones what is missing, installs and links it | `--preview` |
| `update` | pulls, then runs `install` | `--preview` |
| `deinstall` | removes the links, runs `make deinstall` | `--preview` |
| `delete` | deletes the whole repository directory | `--preview` |

`deinstall` and `delete` ask their question also with `--preview`.

For all four a name that is not one repository of the config exits 2 before
anything happens, and a filter that matches nothing exits 1. Without a
selection, outside every configured repository, they print a warning on
stderr, do nothing and exit 0. Only `update --system` still updates the
operating system then.

An address exits 2 as well. Fetch the repository with `pkgmgr clone ADDRESS`,
look at it, and then run `pkgmgr install NAME`.

## install

```bash
pkgmgr install mytool
pkgmgr install --all --preview
```

For each selected repository `install` clones it when its directory is
missing, compares it with the `verified` entry of its config, and then
installs it. Six installers exist, in this order of preference: Makefile,
Arch PKGBUILD, Debian control, RPM spec, Nix flake and Python. A Makefile
without an `install` target does not count, and neither does a
`pyproject.toml` that only holds settings of tools.

A folder that belongs to another user of the computer is not installed, because
the installer would run what that user wrote. Folders of root are fine, and with
`sudo` your own too. Keep the base folder closed to other users, so that nobody
can exchange a folder in it.

When an installer fails, the next one takes over. Python uses the pip that
`PKGMGR_PIP` names, else the virtual environment you have activated, else
`~/.venvs/NAME`. The environment that pkgmgr itself runs from does not count as
activated, so your projects never mix with pkgmgr. Only from `~/.venvs/NAME` it
links the command, unless the config, the PATH or the folder of the links has
one already. That link does not count as
installed: the next `install` or `update` starts with the preferred installer
again.

Only a link is ever replaced. When a file or folder of yours lies where the link
or the alias goes, it stays, and pkgmgr names it on stderr. Move or rename it
and run `install` again to get the link. A program of that name on your PATH
stays as well, but pkgmgr takes it for the command of the repository and may
then skip the installation. Rename it if it is something else.

When pip fails because setuptools cannot tell which folders of a project belong
to its package, one line after the output of pip says so, and what the owner of
the project can add to its `pyproject.toml`.

When the comparison fails, `install` asks whether to go on. Without a yes it
skips the repository and keeps no new clone of it. See
[verified repositories](config.md#verified-repositories).

When the entry pins keys and no commit, a missing repository is cloned at its
[newest signed state](config.md#the-newest-signed-state). A fresh merge arrives
with the next release, because the owner signs releases. Without a signed
version the repository is not installed, and no option changes that.

A checkout that is there already is installed only when its commit is signed in
that way. When it is newer than the newest signed state, `install` names that
state and asks. The next release brings the checkout forward.

A repository that fails does not stop the others. At the end pkgmgr lists the
failures and exits 1.

| Option | Meaning |
| --- | --- |
| `--update` | run the installers again although the command is installed already |
| `--clone-mode ssh\|https\|shallow` | how a missing repository is cloned; default: `clone_mode` of its config entry, else `ssh` |
| `--no-verification` | skip the comparison with the `verified` entry; a missing signed version still stops |
| `--quiet` | leave out most messages, also the list of failures |
| `--silent` | ask nothing and exit 0 although a repository failed, but 1 when a signed version is missing |
| `--dependencies` | has no effect: no installer reads it |

With `--silent` a repository that is not what its `verified` entry pins is
skipped, and a failed ssh clone is not tried again over https.

A dry run of a repository that is not cloned yet shows only the clone
step. The install steps need the working copy, so the dry run then
reports an error and exits 1.

## update

```bash
pkgmgr update --all
pkgmgr update mytool --system
```

`update` pulls each selected repository and installs it again, with the
checks of [`pull`](../tools/git.md#pull). When the entry pins keys, both steps
take the newest signed state and never go back. A repository that is not on
disk yet is cloned by the install step, so `update --all` clones every
repository of the config that is missing, the default list included.

Several repositories are updated at the same time: `--jobs` (`-j`) says how
many, by default as many as there are CPUs, at most 8. `--jobs 1` goes one by
one. The output of a repository is not mixed with that of another one, and
the output, the questions and the list of failures have the same order in every
run.

What writes into a folder that others use too goes one by one in that order:

- `make install`, packages of the distribution and of Nix, and the `pip` of
  `PKGMGR_PIP` or of a virtual environment that you have activated,
- every `pip`, when your settings of pip name a `target`, a `prefix` or a `python`,
- repositories with the same name or alias, with the same checkout, with one
  checkout inside the other, or with worktrees or folders of the same repository.

The repository whose turn it is has the terminal, as with `--jobs 1`. A program
of a later one that asks for a password there, such as git, ssh or pip, waits
with its question for its turn. Only the question for a user name, and that of
`sudo`, can stand there earlier. Then pkgmgr says which repository waits for an
answer. When the repository whose turn it is writes nothing for 10 seconds, a
later one may ask first, because it can hold what the other one waits for. An
ssh agent or a credential helper spares you the wait. The pinentry of GPG belongs
to an agent outside pkgmgr and does not know this order. Started with `&`, or as
the first program of a container, `update` works on one repository after the
other, because it cannot pass the terminal on there.

This order holds only inside one pkgmgr. When the `make install` of a repository
starts pkgmgr itself, that one does not know which others are pulled or installed
at the same moment, and can change a checkout that `update` is working on. Use
`--jobs 1` for such a repository.

A repository that fails does not stop the others, nor does one whose process
is killed. At the end pkgmgr lists the failures and exits 1, unless `--silent`
is given. When a signed version is missing it exits 1 with `--silent` too.
`--quiet` also leaves out that list.

When a repository was installed by Nix, its checkout is gone and the clone
fails, the installed package stays as it is. pkgmgr names it, together with the
command that removes it and the one that brings the checkout back once the
server answers.

`--system` also upgrades all packages of the operating system after the
repositories, with `sudo` and without a question. It runs only when every
repository succeeded or `--silent` is given. A name or a filter that matches
nothing stops the command before the system update.

## deinstall

```bash
pkgmgr deinstall mytool
```

`deinstall` asks one question per repository that names everything it is about
to do. After a yes it removes the command links and runs `make deinstall`. The
repository directory stays.

- It removes only links that pkgmgr can have made for this repository, under
  its name and its alias. Another link of that name stays and is reported with
  its target.
- `make deinstall` runs only when the makefile of the repository has that
  target. pkgmgr reads the makefile as text for that. When the text cannot tell,
  for example because the makefile includes others, the question says so.
- It never removes a package from the Nix profile. When the checkout of the
  repository is gone, it names the package and the command that removes it. With
  a checkout, `nix profile list` shows the package and `nix profile remove NAME`
  removes it.

Any answer but yes changes nothing in that repository. pkgmgr goes on with the
next one and exits 1 at the end. A link that cannot be removed or a failed
`make deinstall` also exits 1.

With `--preview` the question is still asked. pkgmgr then prints the links
and the `make` command and changes nothing.

## delete

```bash
pkgmgr delete mytool --list
pkgmgr delete mytool
```

`delete` removes the whole directory of the repository from disk, with its git
history and every file git ignores. The remote and the config entry stay, so
`pkgmgr install` can clone it again.

It refuses a repository that may hold work found nowhere else, and names what
it found:

- changed or untracked files, or a stash
- commits of a branch, of a detached HEAD or of another ref, or git notes, that
  were on no remote at the last fetch
- linked worktrees that need its git history
- submodules, because nobody checks the work inside them
- content of Git LFS or git-annex, because git cannot tell whether a server has
  it
- ignored files that nothing brings back, such as `.env` or a key, by the same
  rule as [a cleanup of worktrees](../branches/worktree.md#what-a-cleanup-keeps);
  the pin `worktree-disposable` does not count here
- a repository inside this one, in an ignored or in a tracked folder
- a rebase, merge, cherry-pick, revert, bisect or merge of notes that is not
  finished
- a file system that is mounted in it
- another repository of the config that borrows its git objects, made with
  `git clone --shared` or `--reference`. Run `git repack -a -d` in that one and
  remove its `.git/objects/info/alternates` to make it stand alone

A directory that is a symbolic link, no git repository or only a folder inside
another one is refused as well. So is one that
[cannot be read](unsaved.md#what-it-cannot-read), for example because a branch
file is damaged. Save what you need elsewhere, or remove the directory by hand.

Three things it does not notice, so check them yourself:

- a commit that only a tag on this machine holds
- a commit that a remote listed at the last fetch although nobody pushed it
  there. `delete` believes what each remote says
- a clone that borrows the git objects of this one and is in no config

Otherwise `delete` asks one question per repository. It names the real path when
a symbolic link lies on the way. After a yes it checks again and deletes exactly
that directory. A refusal, any answer but yes and a failed
deletion exit 1 after every repository was attempted.

To see such work in all repositories without deleting anything, run
[`pkgmgr unsaved`](unsaved.md).

`--list` prints which directories would go and which are refused, and asks
nothing. With `--preview` the question is still asked. After a yes pkgmgr
prints what it would delete and deletes nothing.
