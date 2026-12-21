from __future__ import annotations

import fnmatch
import os
import stat

from pkgmgr.actions.branch.nofollow import canonical, remove_entry
from pkgmgr.actions.branch.sweep.probes import _git
from pkgmgr.actions.branch.sweep.worktrees import (
    _linked_meta,
    _registrations,
    _worktrees,
)
from pkgmgr.core.git.errors import GitBaseError, GitRunError
from pkgmgr.core.git.run import run

from ..levels import MEDIUM, item
from ..tmp_items import _mount_hold

SECRET_PATTERNS = (
    ".env",
    ".env.*",
    "*.env",
    "*.key",
    "*.pem",
    "*.p12",
    "*.pfx",
    "*.kdbx",
    "id_rsa*",
    "id_ed25519*",
    "id_ecdsa*",
    "id_dsa*",
    "*vault*",
    "*secret*",
    "*credential*",
    "*token*",
    "*password*",
    ".netrc",
    ".envrc",
    ".npmrc",
    ".pypirc",
    ".htpasswd",
    ".git-credentials",
    "*.gpg",
    "*.asc",
    "*.jks",
    "*.keystore",
    "*.tfstate",
    "*.tfstate.*",
    "*.tfvars",
    "*.kubeconfig",
    "kubeconfig",
    ".pgpass",
    ".my.cnf",
    ".docker",
    "auth.json",
    "*.ppk",
    "*.keytab",
    "*.ovpn",
    "*key*.json",
    "*-sa.json",
    "*.p8",
    "*.age",
    "keys.txt",
    ".s3cfg",
    "rclone.conf",
    ".terraformrc",
    "terraform.rc",
    ".yarnrc",
    ".yarnrc.yml",
    "settings.xml",
    "hosts.yml",
    ".boto",
    ".aws",
    ".ssh",
    ".gnupg",
    "authorized_keys*",
    "known_hosts*",
)
STATE_PATTERNS = (
    ".state",
    ".claude",
    ".codex",
    ".gemini",
    ".agents",
    ".cursor",
    ".aider*",
    ".idea",
    ".vscode",
    ".mcp.json",
    "*.sqlite",
    "*.sqlite3",
    "*.db",
)
GIT_DIR_NAMES = {"HEAD", "objects", "refs"}
SECRET = "secret"
STATE = "state"
CHECKOUT = "checkout"
UNREADABLE = "unreadable"
MOUNT = "mount"
EXCLUDED = "excluded"
KEPT_NOTES = {
    SECRET: "kept as secrets",
    STATE: "kept as tool state or data",
    CHECKOUT: "kept: hold a git checkout or git directory",
    UNREADABLE: "kept: hold unreadable entries",
    MOUNT: "kept: are or hold a mount point, or the mount table is unreadable",
    EXCLUDED: "kept: matched by no pattern of the repository's .gitignore files",
}
WOULD_REMOVE = "Would remove "
DRY_RUN = ["-c", "core.quotePath=false", "clean", "-X", "-n", "-d"]
SOURCES = ["check-ignore", "-v", "-z", "--stdin"]
GITIGNORE = ".gitignore"


def _matches(name: str, patterns: tuple[str, ...]) -> bool:
    lower = name.lower()
    return any(fnmatch.fnmatchcase(lower, pattern) for pattern in patterns)


def is_secret(name: str) -> bool:
    """
    Args:
        name: one path component.

    Returns:
        True when it matches a SECRET_PATTERNS entry, case ignored.
    """
    return _matches(name, SECRET_PATTERNS)


def _name_hold(name: str) -> str | None:
    if is_secret(name):
        return SECRET
    if _matches(name, STATE_PATTERNS):
        return STATE
    return None


def _names_hold(names: list[str]) -> str | None:
    holds = {_name_hold(name) for name in names}
    for hold in (SECRET, STATE):
        if hold in holds:
            return hold
    if ".git" in names or GIT_DIR_NAMES.issubset(names):
        return CHECKOUT
    return None


def _listing(top: str, names: list[str], dev: int) -> tuple[str | None, int]:
    hold = _names_hold(names)
    if hold:
        return hold, 0
    size = 0
    for name in names:
        try:
            st = os.lstat(os.path.join(top, name))
        except OSError:
            return UNREADABLE, size
        if st.st_dev != dev:
            return MOUNT, size
        size += st.st_blocks * 512
    return None, size


def _scan(path: str, relative: str) -> tuple[str | None, int]:
    """
    Args:
        path: absolute path of an ignored file or directory.
        relative: the same path relative to its worktree root.

    Returns:
        What keeps the path, or None: SECRET or STATE when a component of
        relative or any name below path matches a SECRET_PATTERNS or
        STATE_PATTERNS entry, MOUNT when path is or holds a mount point or
        an entry on another device, CHECKOUT when a `.git` entry or a
        directory holding HEAD, objects and refs lies at or below it,
        UNREADABLE when an entry below cannot be read; and the allocated
        bytes, symlinks never followed, no device crossed.
    """
    hold = _names_hold([part for part in relative.split("/") if part])
    if hold in (SECRET, STATE):
        return hold, 0
    st = os.lstat(path)
    size = st.st_blocks * 512
    if _mount_hold(path):
        return MOUNT, size
    if not stat.S_ISDIR(st.st_mode):
        return None, size
    failed: list[OSError] = []
    for top, dirs, files in os.walk(path, onerror=failed.append):
        hold, grown = _listing(top, [*dirs, *files], st.st_dev)
        size += grown
        if hold:
            return hold, size
    return (UNREADABLE if failed else None), size


def _listed(tree: str, pathspec: list[str]) -> tuple[list[str], int]:
    out = _git([*DRY_RUN, "--", *pathspec], tree)
    paths, quoted = [], 0
    for line in out.splitlines():
        if not line.startswith(WOULD_REMOVE):
            continue
        relative = line[len(WOULD_REMOVE) :]
        if relative.startswith('"'):
            quoted += 1
            continue
        paths.append(relative.rstrip("/"))
    return paths, quoted


def _trees(repo_root: str) -> list[str]:
    registrations = _registrations(repo_root)
    linked = [
        t.path
        for t in _worktrees(repo_root)
        if not (t.main or t.prunable) and _linked_meta(registrations, t.path)
    ]
    paths = [repo_root, *linked]
    seen: list[str] = []
    for path in paths:
        real = os.path.realpath(path)
        if real not in seen and os.path.isdir(real):
            seen.append(real)
    return seen


def _from_gitignore(source: str, pattern: str) -> bool:
    return (
        not os.path.isabs(source)
        and os.path.basename(source) == GITIGNORE
        and not pattern.startswith("!")
    )


def _gitignored(tree: str, relatives: list[str]) -> set[str]:
    """
    Args:
        tree: the worktree root.
        relatives: paths relative to tree.

    Returns:
        Those relatives whose deciding ignore pattern comes from a
        `.gitignore` file of the worktree, never from `$GIT_DIR/info/exclude`
        or a `core.excludesFile`.

    Raises:
        GitRunError: when git check-ignore fails.
    """
    if not relatives:
        return set()
    stdin = "\0".join(relatives) + "\0"
    try:
        out = run(SOURCES, cwd=tree, scan=True, input_text=stdin)
    except GitRunError as exc:
        if exc.returncode == 1:
            return set()
        raise
    fields = out.split("\0")
    return {
        fields[i + 3]
        for i in range(0, len(fields) - 3, 4)
        if _from_gitignore(fields[i], fields[i + 2])
    }


def _tree_items(repo_root: str, tree: str) -> tuple[list[dict], list[str]]:
    paths, quoted = _listed(tree, [])
    ours = _gitignored(tree, paths)
    items: list[dict] = []
    kept = dict.fromkeys(KEPT_NOTES, 0)
    for relative in paths:
        if relative not in ours:
            kept[EXCLUDED] += 1
            continue
        path = os.path.join(tree, relative)
        try:
            hold, size = _scan(path, relative)
        except OSError:
            continue
        if hold:
            kept[hold] += 1
            continue
        items.append(
            item(
                "ignored",
                path,
                MEDIUM,
                "gitignored output: rebuilt on demand, local edits are lost",
                size_bytes=size,
                repo=repo_root,
                worktree=tree,
                relative=relative,
            )
        )
    warnings = [
        f"{tree}: {count} ignored paths {KEPT_NOTES[hold]}"
        for hold, count in kept.items()
        if count
    ]
    if quoted:
        warnings.append(f"{tree}: {quoted} ignored paths with quoted names kept")
    return items, warnings


def ignored_items(repo_roots: list[str]) -> tuple[list[dict], list[str]]:
    """
    Args:
        repo_roots: main worktree roots of the repositories to scan; each
            of their linked worktrees whose registration _linked_meta
            verifies is scanned as well.

    Returns:
        One medium item per path `git clean -X -n -d` would remove that a
        `.gitignore` pattern of the worktree ignores, read without changing
        anything, never one that is or holds a SECRET_PATTERNS or
        STATE_PATTERNS name, a git checkout or git directory, a mount point
        or an unreadable entry, and warnings counting the kept paths and
        naming every repository git could not read.
    """
    items: list[dict] = []
    warnings: list[str] = []
    for repo_root in repo_roots:
        try:
            for tree in _trees(repo_root):
                found, notes = _tree_items(repo_root, tree)
                items += found
                warnings += notes
        except GitBaseError as exc:
            warnings.append(f"{repo_root}: ignored paths unreadable: {exc}")
    return items, warnings


def _still_ignored(tree: str, relative: str) -> bool:
    try:
        listed, _ = _listed(tree, [relative])
        return relative in listed and relative in _gitignored(tree, [relative])
    except GitBaseError:
        return False


def _placed(path: str) -> bool:
    parent, name = os.path.split(path)
    return canonical(parent) and name not in ("", ".", "..")


def delete_ignored(entry: dict) -> str:
    """
    Args:
        entry: an ignored item of the plan; a symbolic link is removed,
            never its target.

    Returns:
        done, or skipped with the reason: a path no longer ignored by a
        `.gitignore` pattern, outside its worktree, in a worktree that is
        no verified worktree of its repository, in a parent that is not
        canonical, gone, or that is or holds a secret, tool state, git
        directory, mount point or unreadable entry.

    Raises:
        OSError: when the delete fails, a parent swapped for a symbolic
            link after the checks included.
        GitBaseError: when the repository's worktrees cannot be read.
    """
    path, tree = entry["name"], entry["worktree"]
    if not (_placed(path) and canonical(tree)):
        return "skipped: path is not canonical"
    if tree not in _trees(entry["repo"]):
        return "skipped: no verified worktree of its repository"
    if not path.startswith(tree.rstrip("/") + "/"):
        return "skipped: outside its worktree"
    relative = path[len(tree.rstrip("/")) + 1 :]
    if not os.path.lexists(path):
        return "skipped: gone"
    hold, _ = _scan(path, relative)
    if hold:
        return f"skipped: is or holds a {hold} entry"
    if not _still_ignored(tree, relative):
        return "skipped: no longer ignored"
    remove_entry(path)
    return "done"
