from __future__ import annotations

import fnmatch
import os
import re
from dataclasses import dataclass

from pkgmgr.core.text import visible

from ..changes import listed
from ..model import MOUNTS_UNREADABLE
from ..probes import _inside

MOUNTINFO = "/proc/self/mountinfo"
CHANGED = "changed"
NEW = "new"
COMMITS = "commits"
WORKTREES = "worktrees"
IGNORED = "ignored"
CLOSED = "closed"
SUBMODULES = "submodules"
STASH = "stash"
OPERATION = "operation"
HISTORY = "history"
LARGE = "large"
MOUNT = "mount"
UNREADABLE = "unreadable"
OCTAL = re.compile(r"\\([0-7]{3})")
GIT_DIR_NAMES = {"HEAD", "objects", "refs"}
IN_PROGRESS = {
    "rebase-merge": "rebase",
    "rebase-apply": "rebase or am",
    "MERGE_HEAD": "merge",
    "MERGE_AUTOSTASH": "merge",
    "CHERRY_PICK_HEAD": "cherry-pick",
    "REVERT_HEAD": "revert",
    "sequencer": "cherry-pick or revert",
    "BISECT_START": "bisect",
    "NOTES_MERGE_PARTIAL": "notes merge",
}
IGNORED_FILES = (
    "ls-files",
    "-t",
    "--others",
    "--ignored",
    "--exclude-standard",
    "--directory",
    "-z",
)
REBUILT_DIRS = {"node_modules", "__pycache__"}
REBUILT_MARKS = {"CACHEDIR.TAG", "pyvenv.cfg"}
BYTECODE = ".pyc"
LIKE_A_SECRET = "looks like a secret"
A_CHECKOUT = "is a git checkout"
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


@dataclass(frozen=True)
class Loss:
    """
    Args:
        kind: what would be lost, one of the kinds above: CLOSED is an ignored
            path nobody can read, HISTORY the git history of submodules, LARGE
            the files of Git LFS or git-annex, and UNREADABLE a checkout whose
            state nobody can tell.
        name: the path, branch or operation as it is, so not fit for a
            terminal; None when the kind has none.
        text: the words for people.
    """

    kind: str
    name: str | None
    text: str


def matches(name: str, patterns: tuple[str, ...]) -> bool:
    lower = name.lower()
    return any(fnmatch.fnmatchcase(lower, pattern) for pattern in patterns)


def is_secret(name: str) -> bool:
    """
    Args:
        name: one path component.

    Returns:
        True when it matches a SECRET_PATTERNS entry, case ignored.
    """
    return matches(name, SECRET_PATTERNS)


def holds_git_dir(names: list[str]) -> bool:
    """
    Args:
        names: the entries of one directory.

    Returns:
        True when the directory is a checkout or a git directory itself.
    """
    return ".git" in names or GIT_DIR_NAMES.issubset(names)


def _char(match: re.Match[str]) -> str:
    return chr(int(match.group(1), 8))


def mount_points() -> list[str] | None:
    """
    Returns:
        Every mount point this process sees; None when the mount table cannot
        be read.
    """
    try:
        with open(MOUNTINFO, encoding="utf-8", errors="surrogateescape") as fh:
            return [OCTAL.sub(_char, line.split()[4]) for line in fh]
    except (OSError, IndexError):
        return None


def operation(git_dir: str) -> Loss | None:
    """
    Args:
        git_dir: the worktree's own git directory.

    Returns:
        The git operation that stopped half way there, whose progress and
        autostash no ref holds; None when there is none.
    """
    return next(
        (
            Loss(OPERATION, name, f"{name} in progress")
            for entry, name in IN_PROGRESS.items()
            if os.path.lexists(os.path.join(git_dir, entry))
        ),
        None,
    )


def submodule_history(git_dir: str) -> Loss | None:
    """
    Args:
        git_dir: the own git directory of a checkout.

    Returns:
        That it has the git history of submodules, which stays there when one
        is removed and may hold commits no remote has; None when it has none.
    """
    modules = os.path.join(git_dir, "modules")
    if not os.path.isdir(modules):
        return None
    text = f"nothing checks the history of present or removed submodules in {modules}"
    return Loss(HISTORY, modules, text)


def mounted(tree: str) -> Loss | None:
    """
    Args:
        tree: the root of a worktree about to be removed.

    Returns:
        The mount point at or below it, whose files would go as well, or that
        nobody can tell; None when there is none.
    """
    points = mount_points()
    if points is None:
        return Loss(MOUNT, None, MOUNTS_UNREADABLE)
    inside = next((point for point in points if _inside(point, tree)), None)
    return Loss(MOUNT, inside, f"{inside} is a mount point") if inside else None


def ignored(tree: str, disposable: list[str]) -> list[Loss]:
    """
    Args:
        tree: the root of a worktree about to be removed.
        disposable: ignored paths, relative to tree, that may go.

    Returns:
        The ignored paths nothing brings back, at most one entry per ignored
        file or directory git lists: a secret's name outside a cache or dependency
        directory or a git directory, both IGNORED, or an entry that cannot be
        read, which is CLOSED.

    Raises:
        GitBaseError: when git cannot list the ignored paths.
        UnicodeDecodeError: when one of their names is not UTF-8.
    """
    paths = sorted(path.rstrip("/") for path in listed(tree, IGNORED_FILES))
    found = (_loss(tree, path, disposable) for path in paths if path not in disposable)
    return list(dict.fromkeys(loss for loss in found if loss))


def _named(kind: str, path: str, why: str) -> Loss:
    return Loss(kind, path, visible(f"{path} {why}"))


def _loss(tree: str, relative: str, disposable: list[str]) -> Loss | None:
    full = os.path.join(tree, relative)
    if os.path.islink(full):
        return None
    if is_secret(os.path.basename(relative)):
        return _named(IGNORED, relative, LIKE_A_SECRET)
    return _loss_below(tree, full, disposable) if os.path.isdir(full) else None


def _kept(place: str, names: list[str], disposable: list[str]) -> list[str]:
    return [name for name in names if f"{place}/{name}" not in disposable]


def _loss_below(tree: str, start: str, disposable: list[str]) -> Loss | None:
    unread: list[OSError] = []
    rebuilt: list[str] = []
    for top, dirs, files in os.walk(start, onerror=unread.append):
        place = os.path.relpath(top, tree)
        dirs[:] = _kept(place, dirs, disposable)
        names = [*dirs, *_kept(place, files, disposable)]
        if holds_git_dir(names):
            return _named(IGNORED, place, A_CHECKOUT)
        if os.path.basename(top) in REBUILT_DIRS or REBUILT_MARKS.intersection(files):
            rebuilt.append(top)
        name = None if _within(top, rebuilt) else _irreplaceable_in(top, names)
        if name:
            return _named(IGNORED, os.path.join(place, name), LIKE_A_SECRET)
    if unread:
        closed = os.path.relpath(unread[0].filename, tree)
        return _named(CLOSED, closed, "cannot be read")
    return None


def _within(path: str, roots: list[str]) -> bool:
    return any(_inside(path, root) for root in roots)


def _irreplaceable_in(top: str, names: list[str]) -> str | None:
    found = (
        name
        for name in sorted(names)
        if not name.endswith(BYTECODE)
        and is_secret(name)
        and not os.path.islink(os.path.join(top, name))
    )
    return next(found, None)
