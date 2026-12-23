from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path
from typing import Any

from pkgmgr.cli.context import CLIContext
from pkgmgr.cli.tools.paths import resolve_repository_path
from pkgmgr.cli.tools.workspace import WorkspaceError, missing_folders
from pkgmgr.core.command.run import run_command
from pkgmgr.core.lock import locked
from pkgmgr.core.repository.identifier import get_repo_identifier

Repository = dict[str, Any]


def _ensure_vscode_cli_available() -> None:
    """
    Ensure that the VS Code CLI ('code') is available in PATH.
    """
    if shutil.which("code") is None:
        raise RuntimeError(
            "VS Code CLI ('code') not found in PATH.\n\n"
            "Hint:\n"
            "  Install Visual Studio Code and ensure the 'code' command is available.\n"
            "  VS Code → Command Palette → 'Shell Command: Install code command in PATH'\n"
        )


def _ensure_identifiers_are_filename_safe(identifiers: list[str]) -> None:
    """
    Ensure identifiers can be used in a filename.

    If an identifier contains '/', it likely means the repository has not yet
    been explicitly identified (no short identifier configured).
    """
    invalid = [i for i in identifiers if "/" in i or os.sep in i]
    if invalid:
        raise RuntimeError(
            "Cannot create VS Code workspace.\n\n"
            "The following repositories are not yet identified "
            "(identifier contains '/'): \n"
            + "\n".join(f"  - {i}" for i in invalid)
            + "\n\n"
            "Hint:\n"
            "  The repository has no short identifier yet.\n"
            "  Add an explicit identifier in your configuration before using `pkgmgr workspace open`.\n"
        )


def resolve_workspaces_dir(ctx: CLIContext) -> str:
    """
    Args:
        ctx: the CLI context.

    Returns:
        ``directories.workspaces`` of the config, user-expanded, default
        ``~/Workspaces``.
    """
    directories_cfg = ctx.config_merged.get("directories") or {}
    return os.path.expanduser(directories_cfg.get("workspaces", "~/Workspaces"))


def _build_workspace_filename(identifiers: list[str]) -> str:
    sorted_identifiers = sorted(identifiers)
    return "_".join(sorted_identifiers) + ".code-workspace"


def _build_workspace_data(
    selected: list[Repository], ctx: CLIContext
) -> dict[str, Any]:
    folders = [{"path": resolve_repository_path(repo, ctx)} for repo in selected]
    return {
        "folders": folders,
        "settings": {},
    }


def _create_workspace_file(path: str, data: dict[str, Any]) -> bool:
    """
    Args:
        path: the workspace file to create.
        data: the JSON content to write.

    Returns:
        True when this call created the file, False when it already existed
        and was left untouched.

    Raises:
        OSError: writing, flushing or closing the new file failed; the
            incomplete file this call created is removed first, a pre-existing
            one never is.
    """
    with locked(os.path.realpath(path)):
        created = written = False
        try:
            with open(path, "x", encoding="utf-8") as handle:
                created = True
                json.dump(data, handle, indent=4)
            written = True
        except FileExistsError:
            if created:
                raise
            return False
        finally:
            if created and not written:
                os.unlink(path)
    return True


def _warn_on_stale_folders(
    workspace_file: str, selected: list[Repository], ctx: CLIContext
) -> None:
    """
    Args:
        workspace_file: the existing workspace file, left untouched; one
            warning goes to stderr when it lacks a resolved repository path,
            none when it matches or cannot be read.
        selected: the repositories the file should list.
        ctx: the CLI context.
    """
    expected = [Path(resolve_repository_path(repo, ctx)).resolve() for repo in selected]
    try:
        missing = missing_folders(Path(workspace_file), expected)
    except WorkspaceError:
        return
    if missing:
        print(
            f"Warning: workspace file {workspace_file} lists no folder for "
            + ", ".join(str(path) for path in missing)
            + "; the editor may open a stale folder.",
            file=sys.stderr,
        )


def open_vscode_workspace(
    ctx: CLIContext, selected: list[Repository], preview: bool = False
) -> None:
    """
    Create (if missing) and open a VS Code workspace for the selected repositories.

    Args:
        ctx: the CLI context.
        selected: the repositories.
        preview: only name the workspace file; write and start nothing.

    Policy:
      - Fail with a clear error if VS Code CLI is missing.
      - Fail with a clear error if any repository identifier contains '/', because that
        indicates the repo has not been explicitly identified (no short identifier).
      - Do NOT auto-sanitize identifiers and do NOT create subfolders under workspaces.
    """
    if not selected:
        print("No repositories selected.")
        return

    _ensure_vscode_cli_available()

    identifiers = [get_repo_identifier(repo, ctx.all_repositories) for repo in selected]
    _ensure_identifiers_are_filename_safe(identifiers)

    workspaces_dir = resolve_workspaces_dir(ctx)
    workspace_name = _build_workspace_filename(identifiers)
    workspace_file = os.path.join(workspaces_dir, workspace_name)
    if preview:
        print(f"[PREVIEW] Would open {workspace_file}, and create it if missing.")
        return

    os.makedirs(workspaces_dir, exist_ok=True)
    workspace_data = _build_workspace_data(selected, ctx)

    if _create_workspace_file(workspace_file, workspace_data):
        print(f"Created workspace file: {workspace_file}")
    else:
        print(f"Using existing workspace file: {workspace_file}")
        _warn_on_stale_folders(workspace_file, selected, ctx)

    run_command(["code", workspace_file])
