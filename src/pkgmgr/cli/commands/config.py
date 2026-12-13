# src/pkgmgr/cli/commands/config.py

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import yaml

from pkgmgr.actions.config.add import interactive_add
from pkgmgr.actions.config.init import config_init
from pkgmgr.actions.config.show import show_config
from pkgmgr.cli.context import CLIContext
from pkgmgr.core.config.load import reject_unusable_config_dir
from pkgmgr.core.config.save import save_user_config
from pkgmgr.core.repository.resolve import resolve_repos


def _load_user_config(user_config_path: str) -> dict[str, Any]:
    """
    Args:
      user_config_path: Path of the user config file, ~ is expanded.

    Returns:
      The parsed user config, or {"repositories": []} when the file is absent.

    Raises:
      FileNotFoundError: If the config dir or an ancestor is a dangling symlink.
      NotADirectoryError: If the config dir is not a directory.
      PermissionError: If the config dir or file cannot be accessed.
    """
    user_config_path_expanded = os.path.expanduser(user_config_path)
    reject_unusable_config_dir(Path(user_config_path_expanded).parent)
    try:
        with open(user_config_path_expanded, encoding="utf-8") as f:
            return yaml.safe_load(f) or {"repositories": []}
    except FileNotFoundError:
        return {"repositories": []}


def _find_defaults_source_dir() -> str | None:
    """
    Find the directory inside the installed pkgmgr package that contains
    the default config files.

    Preferred location:
      - <pkg_root>/config
    """
    import pkgmgr  # local import to avoid circular deps

    pkg_root = Path(pkgmgr.__file__).resolve().parent
    cand = pkg_root / "config"
    if cand.is_dir():
        return str(cand)
    return None


def _update_default_configs(user_config_path: str) -> None:
    """
    Copy all default *.yml/*.yaml files from the installed pkgmgr package
    into ~/.config/pkgmgr/, overwriting existing ones – except the user
    config file itself (config.yaml), which is never touched.
    """
    source_dir = _find_defaults_source_dir()
    if not source_dir:
        print(
            "[WARN] No config directory found in "
            "pkgmgr installation. Nothing to update."
        )
        return

    dest_dir = os.path.dirname(os.path.expanduser(user_config_path))
    if not dest_dir:
        dest_dir = os.path.expanduser("~/.config/pkgmgr")
    os.makedirs(dest_dir, exist_ok=True)

    for name in os.listdir(source_dir):
        lower = name.lower()
        if not (lower.endswith((".yml", ".yaml"))):
            continue
        if name == "config.yaml":
            continue

        src = os.path.join(source_dir, name)
        dst = os.path.join(dest_dir, name)

        shutil.copy2(src, dst)
        print(f"[INFO] Updated default config file: {dst}")


def _edit_user_config(user_config_path: str) -> None:
    edit_path = os.path.expanduser(user_config_path)
    edit_dir = os.path.dirname(edit_path)
    if edit_dir:
        os.makedirs(edit_dir, exist_ok=True)
    returncode = subprocess.call(["nano", edit_path])
    if returncode != 0:
        sys.exit(returncode)


def handle_config(args, ctx: CLIContext) -> None:
    """
    Handle 'pkgmgr config' subcommands.
    """
    user_config_path = ctx.user_config_path

    if args.subcommand == "show":
        if args.all or (not args.identifiers):
            show_config([], user_config_path, full_config=True)
        else:
            user_config = _load_user_config(user_config_path)
            selected = resolve_repos(
                args.identifiers, user_config.get("repositories", [])
            )
            if selected:
                show_config(selected, user_config_path, full_config=False)
        return

    if args.subcommand == "add":
        interactive_add(ctx.config_merged, user_config_path)
        return

    if args.subcommand == "edit":
        _edit_user_config(user_config_path)
        return

    if args.subcommand == "init":
        user_config = _load_user_config(user_config_path)
        config_init(
            user_config,
            ctx.config_merged,
            ctx.binaries_dir,
            user_config_path,
        )
        return

    if args.subcommand == "delete":
        user_config = _load_user_config(user_config_path)

        if args.all or not args.identifiers:
            print(
                "[ERROR] 'config delete' requires explicit identifiers. "
                "Use 'config show' to inspect entries."
            )
            return

        to_delete = resolve_repos(args.identifiers, user_config.get("repositories", []))
        new_repos = [
            entry
            for entry in user_config.get("repositories", [])
            if entry not in to_delete
        ]
        user_config["repositories"] = new_repos
        save_user_config(user_config, user_config_path)
        print(f"Deleted {len(to_delete)} entries from user config.")
        return

    if args.subcommand == "ignore":
        user_config = _load_user_config(user_config_path)

        if args.all or not args.identifiers:
            print(
                "[ERROR] 'config ignore' requires explicit identifiers. "
                "Use 'config show' to inspect entries."
            )
            return

        to_modify = resolve_repos(args.identifiers, user_config.get("repositories", []))

        for entry in user_config["repositories"]:
            key = (entry.get("provider"), entry.get("account"), entry.get("repository"))
            for mod in to_modify:
                mod_key = (
                    mod.get("provider"),
                    mod.get("account"),
                    mod.get("repository"),
                )
                if key == mod_key:
                    entry["ignore"] = args.set == "true"
                    print(f"Set ignore for {key} to {entry['ignore']}")

        save_user_config(user_config, user_config_path)
        return

    if args.subcommand == "update":
        _update_default_configs(user_config_path)
        return

    print(f"Unknown config subcommand: {args.subcommand}")
    sys.exit(2)
