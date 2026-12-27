from __future__ import annotations

import errno
import json
import os
import re
import tempfile
from contextlib import ExitStack
from pathlib import Path

from pkgmgr.core.git.urls import without_secrets
from pkgmgr.core.lock import locked

HISTORY = "History"
WORKSPACE_INDENT = 4
SETTINGS_INDENT = 2
AGENT_SETTINGS = {"claude": "~/.claude/settings.json"}
_STRING = r'("(?:\\.|[^"\\])*")'
_COMMENT = re.compile(_STRING + r"|//[^\n]*|/\*.*?\*/", re.DOTALL)
_TRAILING_COMMA = re.compile(_STRING + r"|,(?=\s*[\]}])")
_NO_XATTRS = (errno.ENOTSUP, errno.EOPNOTSUPP)


class WorkspaceError(Exception):
    pass


def directory(text: str) -> Path:
    """
    Args:
        text: a directory path, absolute or starting with ``~``.

    Returns:
        The resolved directory. Raises WorkspaceError when the path is
        relative or no existing directory.
    """
    path = Path(text).expanduser()
    if not path.is_absolute() or not path.is_dir():
        raise WorkspaceError(
            f"{without_secrets(text)} is no existing absolute directory"
        )
    return path.resolve()


def _keep_string(match: re.Match) -> str:
    string = match.group(1)
    return " " if string is None else string


def _load(path: Path, editing: bool = False) -> dict:
    try:
        if not path.is_file():
            raise WorkspaceError(f"cannot read {path}: no regular file")
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as error:
        raise WorkspaceError(f"cannot read {path}: {error}") from error
    plain = _COMMENT.sub(_keep_string, text)
    if editing and plain != text:
        raise WorkspaceError(
            f"{path} has comments, which a rewrite would drop; edit it by hand"
        )
    try:
        data = json.loads(_TRAILING_COMMA.sub(_keep_string, plain))
    except ValueError as error:
        raise WorkspaceError(f"cannot read {path} as JSON: {error}") from error
    if not isinstance(data, dict):
        raise WorkspaceError(f"{path} holds no JSON object")
    return data


def _array(owner: dict, key: str, path: Path, label: str) -> list:
    entries = owner.setdefault(key, [])
    if not isinstance(entries, list):
        raise WorkspaceError(f"{path}: {label} is no JSON array")
    return entries


def _additional_directories(data: dict, settings: Path) -> list[str]:
    permissions = data.setdefault("permissions", {})
    if not isinstance(permissions, dict):
        raise WorkspaceError(f"{settings}: permissions is no JSON object")
    extra = _array(
        permissions,
        "additionalDirectories",
        settings,
        "permissions.additionalDirectories",
    )
    if not all(isinstance(entry, str) for entry in extra):
        raise WorkspaceError(
            f"{settings}: permissions.additionalDirectories holds a non-string entry"
        )
    return extra


def _keep_metadata(real: Path, staged: str) -> None:
    original, copy = real.stat(), os.stat(staged)
    if (original.st_uid, original.st_gid) != (copy.st_uid, copy.st_gid):
        try:
            os.chown(staged, original.st_uid, original.st_gid)
        except PermissionError as error:
            raise WorkspaceError(
                f"cannot keep the owner and group of {real}; edit it by hand"
            ) from error
    try:
        kept = os.listxattr(real)
        for name in set(os.listxattr(staged)) - set(kept):
            os.removexattr(staged, name)
        for name in kept:
            os.setxattr(staged, name, os.getxattr(real, name))
    except OSError as error:
        if error.errno not in _NO_XATTRS:
            raise WorkspaceError(
                f"cannot keep the extended attributes of {real}: {error}"
            ) from error
    os.chmod(staged, original.st_mode & 0o777)


def _save(path: Path, data: dict, indent: int) -> None:
    real = path.resolve()
    ending = "\n" if real.read_text(encoding="utf-8").endswith("\n") else ""
    handle, staged = tempfile.mkstemp(dir=real.parent, prefix=f".{real.name}.")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            out.write(json.dumps(data, indent=indent, ensure_ascii=False) + ending)
        _keep_metadata(real, staged)
        os.replace(staged, real)
    except BaseException:
        Path(staged).unlink(missing_ok=True)
        raise


def folders(workspace: Path, data: dict) -> list[Path]:
    """
    Args:
        workspace: the ``.code-workspace`` file.
        data: its parsed content.

    Returns:
        Every folder path it lists, joined to the file's directory as the
        editor does, lexically, so a workspace opened through a linked
        directory keeps its ``../`` meaning, then resolved.
    """
    return [
        Path(os.path.normpath(workspace.parent / entry["path"])).resolve()
        for entry in _array(data, "folders", workspace, "folders")
        if isinstance(entry, dict) and isinstance(entry.get("path"), str)
    ]


def missing_folders(workspace: Path, expected: list[Path]) -> list[Path]:
    """
    Args:
        workspace: the ``.code-workspace`` file, read and never written.
        expected: the resolved directories it should list.

    Returns:
        The expected directories the file's folders lack, in order.

    Raises:
        WorkspaceError: The file cannot be read.
    """
    listed_folders = folders(workspace, _load(workspace))
    return [path for path in expected if path not in listed_folders]


def _settings_directories(data: dict, settings: Path) -> set[Path]:
    return {
        Path(os.path.expanduser(entry)).resolve()
        for entry in _additional_directories(data, settings)
    }


def listed(
    target: Path, workspace: Path | None, settings: Path | None
) -> dict[str, bool | None]:
    """
    Args:
        target: the resolved directory.
        workspace: the ``.code-workspace`` file, None to skip it.
        settings: the agent settings file, None to skip it.

    Returns:
        ``{"workspace": ..., "settings": ...}``: whether each file lists
        target, None for a skipped or missing settings file.
    """
    found: dict[str, bool | None] = {"workspace": None, "settings": None}
    if workspace is not None:
        found["workspace"] = target in folders(workspace, _load(workspace))
    if settings is not None and settings.is_file():
        found["settings"] = target in _settings_directories(_load(settings), settings)
    return found


def writable(target: Path) -> bool:
    """
    Args:
        target: the directory to probe.

    Returns:
        True when the calling process can create a file in it; the probe
        file is removed again.
    """
    try:
        handle, probe = tempfile.mkstemp(dir=target, prefix=".workspace-probe-")
    except OSError:
        return False
    os.close(handle)
    os.unlink(probe)
    return True


def locate(target: Path, root: Path) -> list[Path]:
    """
    Args:
        target: the resolved directory to look for.
        root: the directory searched for ``.code-workspace`` files.

    Returns:
        Every workspace file under root whose folders include target,
        sorted, skipping editor ``History`` copies and unreadable files.
    """
    if not root.is_dir():
        raise WorkspaceError(f"{root} is no directory")
    hits = []
    for workspace in sorted(root.rglob("*.code-workspace")):
        if HISTORY in workspace.relative_to(root).parts:
            continue
        try:
            entries = folders(workspace, _load(workspace))
        except WorkspaceError:
            continue
        if target in entries:
            hits.append(workspace)
    return hits


def _changes(
    target: Path, workspace: Path, settings: Path | None, before: dict
) -> list[tuple[Path, dict, int]]:
    changes: dict[Path, tuple[Path, dict, int]] = {}

    def document(path: Path, indent: int) -> dict:
        key = path.resolve()
        if key not in changes:
            changes[key] = (path, _load(path, editing=True), indent)
        return changes[key][1]

    if not before["workspace"]:
        _array(
            document(workspace, WORKSPACE_INDENT), "folders", workspace, "folders"
        ).append({"path": os.path.relpath(target, workspace.parent)})
    if settings is not None and not before["settings"]:
        _additional_directories(document(settings, SETTINGS_INDENT), settings).append(
            str(target)
        )
    return list(changes.values())


def _report(
    workspace: Path, settings: Path | None, before: dict, dry_run: bool
) -> list[str]:
    lines = []
    for name, path in (("workspace", workspace), ("settings", settings)):
        if path is None:
            continue
        state = "present" if before[name] else "added"
        suffix = " (dry run)" if dry_run and not before[name] else ""
        lines.append(f"{name}: {state} {path}{suffix}")
    return lines


def add(
    target: Path, workspace: Path, settings: Path | None, dry_run: bool
) -> list[str]:
    """
    Args:
        target: the resolved directory to add.
        workspace: the ``.code-workspace`` file; target is added relative to
            it, as its other folders are.
        settings: the agent settings file whose
            ``permissions.additionalDirectories`` gets target, None to skip.
        dry_run: compute the result without writing.

    Returns:
        One line per file, ``<name>: added|present <path>``, with
        `` (dry run)`` on an addition that was not written. A written add
        holds each file's lock from its read to its replace, so overlapping
        adds keep every target.
    """
    if settings is not None and not settings.is_file():
        raise WorkspaceError(f"{settings} does not exist")
    with ExitStack() as guard:
        if not dry_run:
            files = {path.resolve() for path in (workspace, settings) if path}
            for path in sorted(files):
                guard.enter_context(locked(str(path)))
        before = listed(target, workspace, settings)
        changes = _changes(target, workspace, settings, before)
        if not dry_run:
            for path, data, indent in changes:
                _save(path, data, indent)
    return _report(workspace, settings, before, dry_run)


def check(
    target: Path, workspace: Path | None, settings: Path | None
) -> tuple[list[str], int]:
    """
    Args:
        target: the resolved directory.
        workspace: the ``.code-workspace`` file, None to skip it.
        settings: the agent settings file, None without an agent.

    Returns:
        The report lines and the exit code: 0 when target is writable,
        else 1. With an agent, a not writable target adds ``restart:
        needed`` when the settings file lists it (a running session reloads
        that file, so only a restart helps), else ``restart: not enough,
        add it first`` (the workspace file alone grants nothing until a
        restart).
    """
    found = listed(target, workspace, settings)
    can = writable(target)
    names = ("workspace", "settings") if settings is not None else ("workspace",)
    lines = [
        f"{name}: {'-' if found[name] is None else 'yes' if found[name] else 'no'}"
        for name in names
    ]
    lines.append(f"writable: {'yes' if can else 'no'}")
    if can:
        return lines, 0
    if settings is not None:
        lines.append(
            f"restart: {'needed' if found['settings'] else 'not enough, add it first'}"
        )
    return lines, 1
