# src/pkgmgr/cli/commands/config.py

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from pkgmgr.actions.config.add import config_add
from pkgmgr.actions.config.init import config_init
from pkgmgr.actions.config.show import show_config
from pkgmgr.cli.context import CLIContext
from pkgmgr.core.config.load import load_user_config
from pkgmgr.core.config.save import save_user_config, user_config_lock
from pkgmgr.core.repository.resolve import resolve_repos


def _load_user_config(user_config_path: str) -> dict[str, Any]:
    """
    Args:
      user_config_path: Path of the user config file, ~ is expanded.

    Returns:
      The parsed user config, or {"repositories": []} when the file is absent.

    Raises:
      OSError, UnicodeDecodeError, yaml.YAMLError, TypeError: As
        load_user_config raises them for an unusable or invalid config.
    """
    return load_user_config(user_config_path) or {"repositories": []}


def _delete_entries(identifiers: list[str], user_config_path: str) -> None:
    """
    Args:
        identifiers: the repositories to drop from the user config.
        user_config_path: the user config, loaded and saved here while the
            caller holds its lock.
    """
    user_config = _load_user_config(user_config_path)
    repos = user_config.get("repositories", [])
    to_delete = resolve_repos(identifiers, repos)
    user_config["repositories"] = [entry for entry in repos if entry not in to_delete]
    save_user_config(user_config, user_config_path)
    print(f"Deleted {len(to_delete)} entries from user config.")


def _set_ignore(identifiers: list[str], ignore: bool, user_config_path: str) -> None:
    """
    Args:
        identifiers: the repositories whose ignore flag is set.
        ignore: the new value of the flag.
        user_config_path: the user config, loaded and saved here while the
            caller holds its lock.
    """
    user_config = _load_user_config(user_config_path)
    keys = {
        (mod.get("provider"), mod.get("account"), mod.get("repository"))
        for mod in resolve_repos(identifiers, user_config.get("repositories", []))
    }
    for entry in user_config["repositories"]:
        key = (entry.get("provider"), entry.get("account"), entry.get("repository"))
        if key in keys:
            entry["ignore"] = ignore
            print(f"Set ignore for {key} to {entry['ignore']}")
    save_user_config(user_config, user_config_path)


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
        config_add(args, ctx.config_merged, user_config_path)
        return

    if args.subcommand == "edit":
        _edit_user_config(user_config_path)
        return

    if args.subcommand == "init":
        with user_config_lock(user_config_path):
            config_init(
                _load_user_config(user_config_path),
                ctx.config_merged,
                ctx.binaries_dir,
                user_config_path,
            )
        return

    if args.subcommand == "delete":
        if args.all or not args.identifiers:
            print(
                "[ERROR] 'config delete' requires explicit identifiers. "
                "Use 'config show' to inspect entries."
            )
            return
        with user_config_lock(user_config_path):
            _delete_entries(args.identifiers, user_config_path)
        return

    if args.subcommand == "ignore":
        if args.all or not args.identifiers:
            print(
                "[ERROR] 'config ignore' requires explicit identifiers. "
                "Use 'config show' to inspect entries."
            )
            return
        with user_config_lock(user_config_path):
            _set_ignore(args.identifiers, args.set == "true", user_config_path)
        return

    if args.subcommand == "update":
        _update_default_configs(user_config_path)
        return

    print(f"Unknown config subcommand: {args.subcommand}")
    sys.exit(2)
