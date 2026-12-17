from __future__ import annotations

import os
import stat

from pkgmgr.actions.branch.gc import _describe, _git, _has_submodules
from pkgmgr.core.git.errors import GitBaseError, GitRunError
from pkgmgr.core.git.queries import FILTER_CONFIG, local_config
from pkgmgr.core.git.run import run

REF_NAMESPACES = ("refs/heads", "refs/remotes", "refs/tags")
PEELED = "%(if)%(*objectname)%(then)%(*objectname)%(else)%(objectname)%(end)"
UNMERGED = "unmerged"
CHANGED = "changed"
DELETED = "deleted"
DIRECTORY = "directory"
SPECIAL = "special"
UNHASHABLE = {
    DIRECTORY: "untracked directory or gitlink",
    SPECIAL: "not a regular file",
}
UNREADABLE_INDEX = {
    UNMERGED: "unmerged",
    CHANGED: "index changed during the scan",
}
MAX_REASONS = 5
INDEX = ("ls-files", "--stage", "-v", "-z")
STAGED = ("diff-index", "--cached", "-z", "--no-renames", "--ignore-submodules=all")
UNTRACKED = ("ls-files", "-t", "--others", "--exclude-standard", "-z")
SYMLINK_MODE = "120000"
EXECUTABLE_MODE = "100755"
REGULAR_MODE = "100644"


def _tips(repo: str) -> list[str]:
    out = _git(["for-each-ref", f"--format={PEELED}", *REF_NAMESPACES], repo)
    return sorted(set(out.split()))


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
    hashes = _hashes(tree, [path for path in paths if "\n" not in path])
    settings = (_enabled(tree, "core.filemode"), _enabled(tree, "core.symlinks"))
    return {
        path
        for path in paths
        if _differs(os.path.join(tree, path), index[path], hashes.get(path), settings)
    }


def _changes(tree: str, head: str | None) -> list[tuple[str, str | None]]:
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
    tracked = [
        (path, _blob(index, drifted, path))
        for path in sorted(
            staged.keys() | _edited(tree, index, staged.keys() | flagged) | unmerged
        )
    ]
    untracked = _git(list(UNTRACKED), tree).split("\0")
    return tracked + [(record[2:], None) for record in untracked if record]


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


def _hashes(tree: str, paths: list[str]) -> dict[str, str]:
    hashes: dict[str, str] = {}
    files: list[str] = []
    for path in paths:
        full = os.path.join(tree, path)
        try:
            mode = os.lstat(full).st_mode
        except (FileNotFoundError, NotADirectoryError):
            hashes[path] = DELETED
            continue
        if stat.S_ISREG(mode):
            files.append(path)
        elif stat.S_ISLNK(mode):
            hashes[path] = run(
                ["hash-object", "-t", "blob", "--no-filters", "--stdin"],
                cwd=tree,
                scan=True,
                input_text=os.readlink(full),
            )
        else:
            hashes[path] = DIRECTORY if stat.S_ISDIR(mode) else SPECIAL
    if files:
        out = run(
            ["hash-object", "--no-filters", "--stdin-paths"],
            cwd=tree,
            scan=True,
            input_text="".join(f"{_stdin_path(path)}\n" for path in files),
        )
        hashes.update(zip(files, out.split("\n")))
    return hashes


def _absent(
    repo: str, tips: list[str], wanted: list[tuple[str, set[str]]]
) -> list[str]:
    nul = any(path.endswith("\r") for path, _ in wanted)
    end = "\0" if nul else "\n"
    query = "".join(f"{tip}:{path}{end}" for path, _ in wanted for tip in tips)
    if not query:
        return [path for path, _ in wanted]
    found = run(
        ["cat-file", "--batch-check=%(objectname)", *(["-z"] if nul else [])],
        cwd=repo,
        scan=True,
        input_text=query,
    ).split("\n")
    width = len(tips)
    return [
        path
        for index, (path, blobs) in enumerate(wanted)
        if blobs - set(found[index * width : (index + 1) * width])
    ]


def _reachable(repo: str, head: str | None) -> bool:
    if not head:
        return False
    return bool(
        _git(["for-each-ref", "--count=1", f"--contains={head}", *REF_NAMESPACES], repo)
    )


def _wanted(
    tree: str, hashable: list[tuple[str, str | None]], reasons: list[str]
) -> list[tuple[str, set[str]]]:
    """
    Args:
        tree: the worktree root.
        hashable: (path, index blob or None) of each entry to look up.
        reasons: collects why an entry cannot be hashed.

    Returns:
        (path, blobs) whose work tree or index content must be at that path
        of some ref for the worktree's work to survive.
    """
    hashes = _hashes(tree, [path for path, _ in hashable])
    wanted: list[tuple[str, set[str]]] = []
    for path, index_blob in hashable:
        current = hashes[path]
        if current in UNHASHABLE:
            reasons.append(f"{path}: {UNHASHABLE[current]}")
            continue
        blobs = {current} - {DELETED}
        if index_blob and set(index_blob) != {"0"}:
            blobs.add(index_blob)
        if blobs:
            wanted.append((path, blobs))
    return wanted


def _unpreserved(
    repo: str, record: dict, tips: list[str]
) -> tuple[int | None, list[str]]:
    tree = record["path"]
    if _has_submodules(tree):
        return None, ["submodules, whose config the scan cannot vet"]
    unsafe = local_config(tree, FILTER_CONFIG)
    if unsafe:
        return None, [f"{', '.join(unsafe)} in the repository config"]
    entries = _changes(tree, record["head"])
    reasons: list[str] = []
    if entries and record["branch"] is None and not _reachable(repo, record["head"]):
        reasons.append("detached HEAD reachable from no ref")
    hashable: list[tuple[str, str | None]] = []
    for path, index_blob in entries:
        if "\n" in path:
            reasons.append(f"{path!r}: path with a newline")
        elif index_blob in UNREADABLE_INDEX:
            reasons.append(f"{path}: {UNREADABLE_INDEX[index_blob]}")
        else:
            hashable.append((path, index_blob))
    wanted = _wanted(tree, hashable, reasons)
    reasons += [f"{path}: content in no ref" for path in _absent(repo, tips, wanted)]
    return len(entries), reasons


def preserved(repo: str, records: list[dict]) -> list[dict]:
    """
    Decide for each dirty worktree whether all its work survives its deletion.

    Args:
        repo: main worktree root of the repository.
        records: its worktree records from list_worktrees.

    Returns:
        One entry per dirty or unreadable worktree; `preserved` is true only
        when every changed, staged and untracked file's content is a blob at
        the same path of some branch, remote or tag tip, and a detached HEAD is
        reachable from a ref. `reasons` lists what is not, capped.
    """
    live = [r for r in records if not r["orphaned"] and not r["missing"]]
    tips = _tips(repo) if live else []
    results: list[dict] = []
    for record in live:
        try:
            paths, reasons = _unpreserved(repo, record, tips)
        except (GitBaseError, OSError, UnicodeError) as exc:
            paths, reasons = None, [f"status failed: {_describe(exc)}"]
        if paths == 0:
            continue
        extra = len(reasons) - MAX_REASONS
        results.append(
            {
                "repo": repo,
                "path": record["path"],
                "branch": record["branch"],
                "paths": paths,
                "preserved": not reasons,
                "reasons": reasons[:MAX_REASONS]
                + ([f"... {extra} more"] if extra > 0 else []),
            }
        )
    return results
