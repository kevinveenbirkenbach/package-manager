# unsaved

`pkgmgr unsaved` answers one question: is anything only on this computer? It
prints one line for each place that holds such work. It only reads.

```bash
pkgmgr unsaved
pkgmgr unsaved mytool
pkgmgr unsaved --string alice --json
```

The first command prints, for example:

```text
mytool   setup.cfg is changed; notes.md, todo.md are new
backend  stashed changes
website  not pushed: feature/shop
website  index.html is changed
         in the worktree feature/blog
old      unreadable: it is a symbolic link to /data/old

Looked at 12 repositories.
3 hold work that is only here.
1 could not be checked completely.
8 are clean. 2 are not cloned.
Not checked: tags, submodules (theme),
ignored files such as data.sqlite and caches,
folders that are in no config.
```

Each line starts with the name of the repository. `pkgmgr path website` prints
its folder, and `git worktree list` in there shows its worktrees. When two
repositories share a name, the line has the full one. A second, indented line
names a linked worktree. In scripts, use `--json`.

Without a selection it looks at every cloned repository of the config,
wherever you stand. Unlike other commands it also looks at entries marked
`ignore`, with `--all` and with a filter too. See
[Selecting repositories](../../concepts.md) for the selection options.

## What it finds

- changed files and new files that git does not track yet
- commits of a branch, of a detached HEAD or of another ref such as `refs/wip/x`,
  and git notes, that no remote had at the last fetch
- a stash
- ignored files that look like a secret, such as `.env` or a key. Only the path
  is printed, never the content
- a repository inside this one, in an ignored or in a tracked folder
- a rebase, merge, cherry-pick, revert, bisect or merge of notes that stopped
  half way

A linked worktree with unsaved work gets a line of its own, with its branch or,
without one, its folder. Branches, stashes and notes belong to the repository
and are named once.

The text names five files or branches per kind and counts the rest. The JSON
has them all. Of an ignored folder both name only one path, so look for more in
that folder.

Files under Git LFS, or with a line-ending or `ident` rule, always show as
changed, even when `git status` shows nothing. The check compares the bytes on
disk, because git could start a program that the repository names.

`delete` refuses a repository for the same work, see
[what `delete` refuses](install.md#delete). It also refuses one for a linked
worktree, a submodule, a mounted folder, a git folder that lies elsewhere or a
repository that borrows its git objects, which alone are no unsaved work.

The check reads your own git config, but not `/etc/gitconfig` and no `GIT_*`
variable of your shell. `delete` reads the ones that change the config, so there
the two can differ.

## What it does not check

The last lines of the text say so each time:

- tags: git does not note whether a tag is on the server
- the work inside submodules, which commit of one is staged, and whether you
  staged its removal. The names in brackets are the repositories that have one
- ignored files that do not look like a secret, such as `data.sqlite`, and
  those in a cache or a virtual environment
- the content of files under Git LFS or git-annex. Git holds only a pointer to
  it, so nobody can tell whether a server has the content. The last lines name
  the repositories that keep some, and `delete` refuses them
- folders that are in no config

When the folder of a linked worktree is gone, the last lines name its repository
too. Commits that no ref holds any more, for example after a reset, are not found
either. Your own hooks and settings in `.git` are not looked at.

No server is asked. When somebody deleted a branch on the server since the last
fetch, its commits still count as saved. The check believes what each remote
listed at that fetch, also about commits that you never pushed there. If that
matters, fetch first:

```bash
git fetch --prune
```

Every remote that `git remote` lists counts, also one that is a folder on this
computer, but none that lies in the repository itself. Another
clone that borrows the git objects of this one is not named here, but
[`delete`](install.md#delete) refuses for it. A clone of a
single tag, or a bare one, knows no branch of its server. So its commits show as
not pushed until you fetch the branches.

## Exit codes

| Exit code | Meaning |
| --- | --- |
| 0 | nothing is unsaved |
| 3 | something is unsaved |
| 1 | something could not be read, is not cloned, or a filter matches nothing |
| 2 | usage error, such as a name that is not in the config |

A 1 wins over a 3, and the text still names all work that was found. Not cloned
gives a 1 only for a repository that you named. When no repository is cloned,
the code is 0 and the text says "Looked at 0 repositories".

## What it cannot read

The text shows these as `unreadable`, with the reason. A repository that also
holds work counts here and not below the unsaved ones.

- a symbolic link, a folder inside another repository, and a folder that is no
  repository
- a bare repository. Its worktrees are still looked into
- a branch, a note, a stash, another ref or a worktree whose file in `.git` is
  damaged or lost. Git itself passes over them without an error
- a file or branch whose name is not UTF-8
- a folder that you may not list
- a history that `info/grafts` changes

## Output for scripts

`--json` prints every selected repository, also the clean ones:

```json
{
  "repositories": [
    {
      "identifier": "github.com/alice/website",
      "directory": "/home/alice/website",
      "state": "unsaved",
      "places": [
        {
          "directory": "/home/alice/website",
          "losses": [
            {"kind": "commits", "names": ["feature/shop"]}
          ]
        },
        {
          "directory": "/home/alice/blog",
          "losses": [
            {"kind": "files", "names": ["index.html"]}
          ]
        }
      ],
      "unchecked": []
    }
  ]
}
```

- `directory` is `null` for a config entry that does not tell where its
  repository is.
- `state` is `clean`, `unsaved`, `unreadable` or `absent`, which means not
  cloned.
- `reason` stands only beside `unreadable` and says why. `places` can still
  hold work then.
- `places` holds the folders with unsaved work: the repository itself and its
  linked worktrees.
- `kind` is `files`, `commits`, `ignored`, `stash` or `operation`. `names` holds
  the files, the branches or the operation. It is empty for a stash.
- `unchecked` can hold `submodules`, `large-files` for Git LFS or git-annex, and
  `worktrees` for a linked worktree whose folder is gone. Tags, other ignored
  files and folders in no config are never checked, and the JSON does not repeat
  that.

The names in the JSON are the real ones, with control characters as JSON
escapes. In the text they are backslash escapes, so no name can steer your
terminal.
