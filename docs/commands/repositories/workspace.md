# workspace

`pkgmgr workspace` manages VS Code workspace files and the access of a
coding agent to a directory.

`TARGET` is an absolute directory or a repository identifier. Without it,
the repository of the current directory is used.

| Subcommand | Does | Dry run |
| --- | --- | --- |
| `open [IDENTIFIER ...]` | creates a workspace file when missing and opens it in VS Code | `--preview` |
| `add [TARGET] --workspace FILE` | adds a directory to a workspace file | `--dry-run` |
| `check [TARGET]` | prints whether a directory is listed and writable | reads only |
| `locate` | prints the workspace files that list a directory | reads only |

## open

```bash
pkgmgr workspace open mytool othertool
pkgmgr code mytool
```

`open` creates, when it is missing,
`<directories.workspaces>/<identifiers>.code-workspace` with the
repositories as folders and opens it with VS Code. The default directory
is `~/Workspaces`. The identifiers are sorted and joined with `_`.
`pkgmgr code` is the same command.

A file that exists is opened as it is. pkgmgr warns when it lacks one of
the repositories.

The folders `open` writes are the absolute directories of the
repositories.

`open` exits 1 with a message when no repository is selected, when the
`code` command of VS Code is not installed, or when an identifier holds a
slash and so cannot be part of a file name. Use the alias or the
repository name then.

`--preview` makes the same checks and names the workspace file. It writes
and opens nothing.

## add

```bash
pkgmgr workspace add mytool --workspace ~/Workspaces/work.code-workspace
pkgmgr workspace add /srv/data --workspace work.code-workspace \
  --agent claude --dry-run
```

`add` adds the directory to the folders of the workspace file, as a path
relative to the file. With `--agent claude` it also adds the directory to
`permissions.additionalDirectories` of `~/.claude/settings.json`, or of the
file given with `--settings`.

It prints `workspace: added FILE` or `workspace: present FILE`, and the
same with `settings:` for the settings file.

`add` is idempotent. It rewrites a changed file with a fixed indent, 4
spaces for the workspace file and 2 for the settings file, keeps its
trailing newline and mode, and writes atomically.

Before any write it refuses a relative or missing directory. It also
refuses a file with comments when that file needs a change, because
rewriting would drop them. A file with comments that lists the directory
already is reported as `present`.

## check

```bash
pkgmgr workspace check mytool --workspace work.code-workspace --agent claude
```

`check` prints `workspace:` and, with `--agent`, `settings:`. Each is
`yes`, `no`, or `-` when skipped. It then prints `writable:`, and exits 1
when the directory is not writable.

With `--agent claude`, `check` ends a result that is not writable with one
of two lines:

- `restart: needed` when the settings file lists the directory. A running
  Claude session reloads that file at once, so when the directory is
  listed and still not writable, only a restart helps.
- `restart: not enough, add it first` otherwise, since the workspace file
  alone grants nothing until a restart.

## locate

```bash
pkgmgr workspace locate --folder mytool
```

`locate` prints every `.code-workspace` file under `--root` whose folders
include the directory. The default root is `directories.workspaces`. It
skips the `History` copies of the editor.

## How the files are read

Folder entries are joined to the directory of the workspace file
lexically, as the editor does, before symlinks are resolved. So
`../Repositories/x` keeps its meaning when `~/Workspaces` is a symlink.

Both files are read as JSON with comments and trailing commas, as the
editor writes them.

A `folders`, `permissions` or `additionalDirectories` value of the wrong
type is a usage error in `add` and `check`. `locate` skips such a file.

## Exit codes

| Exit code | Meaning |
| --- | --- |
| 0 | done |
| 1 | `check` found the directory not writable, or `open` could not open a workspace |
| 2 | usage error |
