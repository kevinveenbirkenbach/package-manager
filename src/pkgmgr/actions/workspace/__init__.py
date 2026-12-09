from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

HISTORY = "History"
WORKSPACE_INDENT = 4
SETTINGS_INDENT = 2
AGENT_SETTINGS = {"claude": "~/.claude/settings.json"}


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
        raise WorkspaceError(f"{text} is no existing absolute directory")
    return path.resolve()


def _load(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise WorkspaceError(f"cannot read {path} as JSON: {error}") from error
    if not isinstance(data, dict):
        raise WorkspaceError(f"{path} holds no JSON object")
    return data


def _save(path: Path, data: dict, indent: int) -> None:
    real = path.resolve()
    ending = "\n" if real.read_text(encoding="utf-8").endswith("\n") else ""
    handle, staged = tempfile.mkstemp(dir=real.parent, prefix=f".{real.name}.")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            out.write(json.dumps(data, indent=indent, ensure_ascii=False) + ending)
        os.chmod(staged, real.stat().st_mode & 0o777)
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
        for entry in data.get("folders", [])
        if isinstance(entry, dict) and isinstance(entry.get("path"), str)
    ]


def _settings_directories(data: dict) -> set[Path]:
    extra = (data.get("permissions") or {}).get("additionalDirectories") or []
    return {Path(entry).expanduser().resolve() for entry in extra}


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
        found["settings"] = target in _settings_directories(_load(settings))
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
            data = _load(workspace)
        except WorkspaceError:
            continue
        if target in folders(workspace, data):
            hits.append(workspace)
    return hits


def _with_folder(target: Path, workspace: Path) -> dict:
    data = _load(workspace)
    data.setdefault("folders", []).append(
        {"path": os.path.relpath(target, workspace.parent)}
    )
    return data


def _with_directory(target: Path, settings: Path) -> dict:
    data = _load(settings)
    data.setdefault("permissions", {}).setdefault("additionalDirectories", []).append(
        str(target)
    )
    return data


def _changes(
    target: Path, workspace: Path, settings: Path | None, before: dict
) -> list[tuple[Path, dict, int]]:
    changes: list[tuple[Path, dict, int]] = []
    if not before["workspace"]:
        changes.append((workspace, _with_folder(target, workspace), WORKSPACE_INDENT))
    if settings is not None and not before["settings"]:
        changes.append((settings, _with_directory(target, settings), SETTINGS_INDENT))
    return changes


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
        `` (dry run)`` on an addition that was not written.
    """
    before = listed(target, workspace, settings)
    if settings is not None and before["settings"] is None:
        raise WorkspaceError(f"{settings} does not exist")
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
