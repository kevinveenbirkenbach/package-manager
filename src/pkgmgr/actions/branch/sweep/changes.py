from __future__ import annotations

import hashlib
import os
import stat

from pkgmgr.core.git.errors import GitRunError
from pkgmgr.core.git.run import run

from .probes import _git

UNMERGED = "unmerged"
CHANGED = "changed"
DELETED = "deleted"
DIRECTORY = "directory"
SPECIAL = "special"
INDEX = ("ls-files", "--stage", "-v", "-z")
STAGED = ("diff-index", "--cached", "-z", "--no-renames", "--ignore-submodules=all")
UNTRACKED = ("ls-files", "-t", "--others", "--exclude-standard", "-z")
IGNORE_CASE = ("config", "--type=bool", "--default=false", "--get", "core.ignorecase")
EXACT_CASE = ("-c", "core.ignorecase=false")
SYMLINK_MODE = "120000"
EXECUTABLE_MODE = "100755"
REGULAR_MODE = "100644"


def _index(tree: str) -> tuple[dict[str, tuple[str, str]], set[str]]:
    entries: dict[str, tuple[str, str]] = {}
    flagged: set[str] = set()
    for record in filter(None, _git(list(INDEX), tree).split("\0")):
        meta, _, path = record.partition("\t")
        tag, mode, blob, stage = meta.split(" ")
        entries[path] = (mode, blob if stage == "0" else UNMERGED)
        if tag == "S" or tag.islower():
            flagged.add(path)
    return entries, flagged


def _staged(tree: str, head: str | None, index: dict) -> dict[str, str]:
    if not head:
        return {path: blob for path, (_, blob) in index.items()}
    fields = _git([*STAGED, head, "--"], tree).split("\0")
    return {path: meta.split(" ")[3] for meta, path in zip(fields[::2], fields[1::2])}


def _drifted(index: dict, staged: dict[str, str]) -> set[str]:
    return {
        path
        for path, blob in staged.items()
        if (index[path][1] if path in index else "0" * len(blob))
        not in (blob, UNMERGED)
    }


def _blob(index: dict, drifted: set[str], path: str) -> str | None:
    if path in drifted:
        return CHANGED
    return index[path][1] if path in index else None


def _mode(full: str) -> str:
    st = os.lstat(full)
    if stat.S_ISLNK(st.st_mode):
        return SYMLINK_MODE
    return EXECUTABLE_MODE if st.st_mode & stat.S_IXUSR else REGULAR_MODE


def _enabled(tree: str, key: str) -> bool:
    try:
        return (
            run(["config", "--type=bool", "--get", key], cwd=tree, scan=True) != "false"
        )
    except GitRunError as exc:
        if exc.returncode == 1:
            return True
        raise


def _differs(
    full: str, entry: tuple[str, str], found: str | None, settings: tuple[bool, bool]
) -> bool:
    mode, blob = entry
    filemode, symlinks = settings
    if found != blob:
        return True
    if mode == SYMLINK_MODE and not symlinks:
        return False
    actual = _mode(full)
    if not filemode:
        return (actual == SYMLINK_MODE) != (mode == SYMLINK_MODE)
    return actual != mode


def _edited(tree: str, index: dict, skipped: set[str]) -> set[str]:
    paths = [
        path
        for path, (_, blob) in index.items()
        if blob != UNMERGED and path not in skipped
    ]
    found = hashes(tree, [path for path in paths if "\n" not in path])
    settings = (_enabled(tree, "core.filemode"), _enabled(tree, "core.symlinks"))
    return {
        path
        for path in paths
        if _differs(os.path.join(tree, path), index[path], found.get(path), settings)
    }


def listed(tree: str, listing: tuple[str, ...]) -> list[str]:
    """
    Args:
        tree: the worktree root.
        listing: a `git ls-files -t -z` of files that are not tracked.

    Returns:
        The paths it names. Where git ignores case, also those it names when it
        does not: it hides a file whose name differs from a tracked one in case
        alone, and a pattern may match by one of the two rules only.
    """
    rules: list[tuple[str, ...]] = [()]
    if _git(list(IGNORE_CASE), tree) == "true":
        rules.append(EXACT_CASE)
    records = [_git([*rule, *listing], tree).split("\0") for rule in rules]
    return list(dict.fromkeys(name[2:] for names in records for name in names if name))


def _ignored(tree: str, paths: list[str]) -> set[str]:
    """
    Args:
        tree: the worktree root.
        paths: directories in it.

    Returns:
        Those that git ignores; none when it cannot be asked about a name.
    """
    try:
        listed = run(
            ["check-ignore", "-z", "--stdin"],
            cwd=tree,
            scan=True,
            input_text="".join(f"./{path}\0" for path in paths),
        )
    except UnicodeEncodeError:
        return set()
    except GitRunError as exc:
        if exc.returncode == 1:
            return set()
        raise
    return {path.removeprefix("./") for path in listed.split("\0")}


def _closed(tree: str) -> list[str]:
    """
    Args:
        tree: the worktree root.

    Returns:
        The untracked directories nobody but their owner can open. git warns
        about them and lists nothing, so without this they look like no file.
        An ignored one belongs to the ignored files, which are read apart.
    """
    paths = listed(tree, (*UNTRACKED, "--directory"))
    folders = [path.rstrip("/") for path in paths if path.endswith("/")]
    closed: list[str] = []
    while folders:
        folder = folders.pop()
        try:
            with os.scandir(os.path.join(tree, folder)) as entries:
                folders += [
                    os.path.join(folder, entry.name)
                    for entry in entries
                    if entry.is_dir(follow_symlinks=False)
                ]
        except OSError:
            closed.append(folder)
    ignored = _ignored(tree, closed) if closed else set()
    return sorted(set(closed) - ignored)


def _untracked(tree: str) -> list[str]:
    return listed(tree, UNTRACKED) + _closed(tree)


def _absent(tree: str, flagged: set[str]) -> set[str]:
    """
    Args:
        tree: the worktree root.
        flagged: the paths marked skip-worktree or assume-unchanged.

    Returns:
        Those a sparse checkout left out; the others are on disk, where an
        edit hides from git status behind the mark.
    """
    return {path for path in flagged if not os.path.lexists(os.path.join(tree, path))}


def _stamp(path: str) -> tuple[int, int] | None:
    try:
        st = os.lstat(path)
    except OSError:
        return None
    return st.st_size, st.st_mtime_ns


def _with_content(tree: str, path: str) -> list[str]:
    """
    Args:
        tree: the worktree root.
        path: a path in it.

    Returns:
        The path and, when it is a directory, everything below it.
    """
    found = [path]
    full = os.path.join(tree, path)
    for top, dirs, files in [] if os.path.islink(full) else os.walk(full):
        dirs.sort()
        found += [os.path.join(top, name) for name in sorted([*dirs, *files])]
    return found


def digest(tree: str, paths: list[str]) -> str:
    """
    Args:
        tree: the worktree root.
        paths: its changed paths. A directory, such as a checkout git lists as
            one path, stands for all that is in it.

    Returns:
        A digest that changes with the paths and with a later edit of one.
    """
    seen = hashlib.sha256()
    for path in paths:
        for name in _with_content(tree, path):
            seen.update(repr((name, _stamp(os.path.join(tree, name)))).encode())
    return seen.hexdigest()[:16]


def changed_entries(tree: str, head: str | None) -> list[tuple[str, str | None]]:
    """
    Args:
        tree: the worktree root.
        head: its HEAD commit, None when unborn.

    Returns:
        (path, index blob, UNMERGED, CHANGED or None) per changed, staged,
        unmerged and untracked entry, read without running a filter driver
        or hook from the worktree's config; CHANGED marks a staged path
        whose blob in the staged diff is not the one the index listing
        showed, because the index changed between the two reads.
    """
    index, flagged = _index(tree)
    staged = _staged(tree, head, index)
    drifted = _drifted(index, staged)
    unmerged = {path for path, (_, blob) in index.items() if blob == UNMERGED}
    known = staged.keys() | _absent(tree, flagged)
    tracked = [
        (path, _blob(index, drifted, path))
        for path in sorted(staged.keys() | _edited(tree, index, known) | unmerged)
    ]
    return tracked + [(path, None) for path in _untracked(tree)]


def _head(tree: str) -> str | None:
    try:
        return _git(["rev-parse", "--verify", "--quiet", "HEAD^{commit}"], tree)
    except GitRunError as exc:
        if exc.returncode == 1:
            return None
        raise


def worktree_status(tree: str) -> tuple[list[str], int, int, int]:
    """
    Args:
        tree: the worktree root.

    Returns:
        The changed paths and the staged, unstaged and untracked counts, read
        without running a filter driver or hook from the worktree's config.
        More counts as changed than in git status: a file a clean filter
        would normalize, and an edit behind skip-worktree or assume-unchanged.
    """
    index, flagged = _index(tree)
    unmerged = {path for path, (_, blob) in index.items() if blob == UNMERGED}
    staged = _staged(tree, _head(tree), index).keys() | unmerged
    unstaged = _edited(tree, index, _absent(tree, flagged))
    untracked = _untracked(tree)
    return (
        sorted(staged | unstaged) + untracked,
        len(staged),
        len(unstaged),
        len(untracked),
    )


def _stdin_path(path: str) -> str:
    """
    Args:
        path: a work tree path without a newline.

    Returns:
        The line hash-object --stdin-paths reads back as path: C-quoted when
        it starts with a quote or holds a carriage return, which git's line
        reader would otherwise strip before the newline.
    """
    if not path.startswith('"') and "\r" not in path:
        return path
    quoted = path.replace("\\", "\\\\").replace('"', '\\"').replace("\r", "\\r")
    return f'"{quoted}"'


def hashes(tree: str, paths: list[str]) -> dict[str, str]:
    """
    Args:
        tree: the worktree root.
        paths: work tree paths without a newline.

    Returns:
        Each path's blob id hashed without filters, or DELETED, DIRECTORY or
        SPECIAL for a path that is gone, a directory or no regular file or
        symbolic link; special files are never opened.
    """
    found: dict[str, str] = {}
    files: list[str] = []
    for path in paths:
        full = os.path.join(tree, path)
        try:
            mode = os.lstat(full).st_mode
        except (FileNotFoundError, NotADirectoryError):
            found[path] = DELETED
            continue
        if stat.S_ISREG(mode):
            files.append(path)
        elif stat.S_ISLNK(mode):
            found[path] = run(
                ["hash-object", "-t", "blob", "--no-filters", "--stdin"],
                cwd=tree,
                scan=True,
                input_text=os.readlink(full),
            )
        else:
            found[path] = DIRECTORY if stat.S_ISDIR(mode) else SPECIAL
    if files:
        out = run(
            ["hash-object", "--no-filters", "--stdin-paths"],
            cwd=tree,
            scan=True,
            input_text="".join(f"{_stdin_path(path)}\n" for path in files),
        )
        found.update(zip(files, out.split("\n")))
    return found
