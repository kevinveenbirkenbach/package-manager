from __future__ import annotations

import os
import stat

from pkgmgr.actions.branch.gc import _describe, _git, _has_submodules
from pkgmgr.core.git.errors import GitBaseError
from pkgmgr.core.git.queries import FILTER_CONFIG, local_config
from pkgmgr.core.git.run import run

REF_NAMESPACES = ("refs/heads", "refs/remotes", "refs/tags")
PEELED = "%(if)%(*objectname)%(then)%(*objectname)%(else)%(objectname)%(end)"
UNMERGED = "unmerged"
DELETED = "deleted"
DIRECTORY = "directory"
SPECIAL = "special"
UNHASHABLE = {
    DIRECTORY: "untracked directory or gitlink",
    SPECIAL: "not a regular file",
}
MAX_REASONS = 5
INDEX = ("ls-files", "--stage", "-v", "-z")
STAGED = ("diff-index", "--cached", "-z", "--no-renames", "--ignore-submodules=all")
UNTRACKED = ("ls-files", "-t", "--others", "--exclude-standard", "-z")
INDEX_FILE = ("rev-parse", "--path-format=absolute", "--git-path", "index")
SYMLINK_MODE = "120000"
EXECUTABLE_MODE = "100755"
REGULAR_MODE = "100644"


def _tips(repo: str) -> list[str]:
    out = _git(["for-each-ref", f"--format={PEELED}", *REF_NAMESPACES], repo)
    return sorted(set(out.split()))


def _index(tree: str) -> dict[str, tuple[str, str]]:
    entries: dict[str, tuple[str, str]] = {}
    for record in filter(None, _git(list(INDEX), tree).split("\0")):
        meta, _, path = record.partition("\t")
        tag, mode, blob, stage = meta.split(" ")
        if stage != "0":
            entries[path] = (mode, UNMERGED)
        elif tag != "S" and not tag.islower():
            entries[path] = (mode, blob)
    return entries


def _staged(tree: str, head: str | None, index: dict) -> set[str]:
    if not head:
        return set(index)
    fields = _git([*STAGED, head, "--"], tree).split("\0")
    return set(fields[1::2])


def _touched(tree: str, index: dict) -> list[str]:
    written = os.lstat(_git(list(INDEX_FILE), tree)).st_mtime_ns
    touched: list[str] = []
    for path, (_, blob) in index.items():
        if blob == UNMERGED:
            continue
        try:
            changed = os.lstat(os.path.join(tree, path)).st_ctime_ns
        except (FileNotFoundError, NotADirectoryError):
            changed = written
        if changed >= written:
            touched.append(path)
    return touched


def _mode(full: str) -> str:
    st = os.lstat(full)
    if stat.S_ISLNK(st.st_mode):
        return SYMLINK_MODE
    return EXECUTABLE_MODE if st.st_mode & stat.S_IXUSR else REGULAR_MODE


def _edited(tree: str, index: dict, touched: list[str]) -> set[str]:
    hashes = _hashes(tree, [path for path in touched if "\n" not in path])
    edited: set[str] = set()
    for path in touched:
        mode, blob = index[path]
        found = hashes.get(path)
        if found != blob or _mode(os.path.join(tree, path)) != mode:
            edited.add(path)
    return edited


def _changes(tree: str, head: str | None) -> list[tuple[str, str | None]]:
    """
    Args:
        tree: the worktree root.
        head: its HEAD commit, None when unborn.

    Returns:
        (path, index blob, UNMERGED or None) per changed, staged, unmerged
        and untracked entry, read without running a filter driver or hook
        from the worktree's config.
    """
    index = _index(tree)
    staged = _staged(tree, head, index)
    touched = [path for path in _touched(tree, index) if path not in staged]
    unmerged = {path for path, (_, blob) in index.items() if blob == UNMERGED}
    tracked = [
        (path, index[path][1] if path in index else None)
        for path in sorted(staged | _edited(tree, index, touched) | unmerged)
    ]
    untracked = _git(list(UNTRACKED), tree).split("\0")
    return tracked + [(record[2:], None) for record in untracked if record]


def _hashes(tree: str, paths: list[str]) -> dict[str, str]:
    hashes: dict[str, str] = {}
    files: list[str] = []
    for path in paths:
        full = os.path.join(tree, path)
        try:
            mode = os.lstat(full).st_mode
        except FileNotFoundError:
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
            input_text="".join(f"{path}\n" for path in files),
        )
        hashes.update(zip(files, out.split("\n")))
    return hashes


def _absent(
    repo: str, tips: list[str], wanted: list[tuple[str, set[str]]]
) -> list[str]:
    query = "".join(f"{tip}:{path}\n" for path, _ in wanted for tip in tips)
    if not query:
        return [path for path, _ in wanted]
    found = run(
        ["cat-file", "--batch-check=%(objectname)"],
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
        elif index_blob == UNMERGED:
            reasons.append(f"{path}: unmerged")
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
