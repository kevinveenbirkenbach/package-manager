# src/pkgmgr/cli/commands/config.py

from __future__ import annotations

import os
import subprocess
import sys
from contextlib import nullcontext
from pathlib import Path
from typing import Any

from pkgmgr.actions.config.add import _load_user_config, config_add
from pkgmgr.actions.config.init import config_init
from pkgmgr.actions.config.show import show_config
from pkgmgr.cli.context import CLIContext
from pkgmgr.core.config.load import reject_unusable_config_dir
from pkgmgr.core.config.save import save_user_config, user_config_lock
from pkgmgr.core.lock import write_atomic
from pkgmgr.core.repository.resolve import resolve_repos


def _key(entry: dict[str, Any]) -> tuple[Any, Any, Any]:
    return entry.get("provider"), entry.get("account"), entry.get("repository")


def _delete_entries(
    identifiers: list[str], user_config_path: str, preview: bool
) -> None:
    """
    Args:
        identifiers: the repositories to drop from the user config.
        user_config_path: the user config, loaded and saved here while the
            caller holds its lock.
        preview: only name the entries.
    """
    user_config = _load_user_config(user_config_path)
    repos = user_config["repositories"]
    to_delete = resolve_repos(identifiers, repos)
    if preview:
        for entry in to_delete:
            name = "/".join(map(str, _key(entry)))
            print(f"[PREVIEW] Would delete {name} from the user config.")
        return
    user_config["repositories"] = [entry for entry in repos if entry not in to_delete]
    save_user_config(user_config, user_config_path)
    print(f"Deleted {len(to_delete)} entries from user config.")


def _set_ignore(
    identifiers: list[str], ignore: bool, user_config_path: str, preview: bool
) -> None:
    """
    Args:
        identifiers: the repositories whose ignore flag is set.
        ignore: the new value of the flag.
        user_config_path: the user config, loaded here and saved if a flag
            changed, while the caller holds its lock.
        preview: only name the entries.
    """
    user_config = _load_user_config(user_config_path)
    keys = {_key(e) for e in resolve_repos(identifiers, user_config["repositories"])}
    label = "[PREVIEW] Would set" if preview else "Set"
    changed = False
    for entry in user_config["repositories"]:
        key = _key(entry)
        if key in keys:
            changed |= entry.get("ignore") != ignore
            entry["ignore"] = ignore
            print(f"{label} ignore for {key} to {ignore}")
    if changed and not preview:
        save_user_config(user_config, user_config_path)


def _change_entries(args, user_config_path: str) -> None:
    """
    Args:
        args: the parsed arguments of 'config delete' or 'config ignore'.
        user_config_path: the user config, which --preview and --list leave as
            it is.

    Raises:
        SystemExit: code 2 when no repository is named, or as resolve_repos
            raises it.
    """
    if args.all or not args.identifiers:
        print(
            f"[ERROR] 'config {args.subcommand}' needs the names of the "
            "repositories, so nothing was changed. Run 'pkgmgr config show' to see "
            "the entries.",
            file=sys.stderr,
        )
        sys.exit(2)
    preview = args.preview or args.list
    with nullcontext() if preview else user_config_lock(user_config_path):
        if args.subcommand == "delete":
            _delete_entries(args.identifiers, user_config_path, preview)
        else:
            ignore = args.set == "true"
            _set_ignore(args.identifiers, ignore, user_config_path, preview)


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

        write_atomic(os.path.realpath(dst), Path(src).read_text(encoding="utf-8"))
        print(f"[INFO] Updated default config file: {dst}")


def _edit_user_config(user_config_path: str) -> None:
    edit_path = os.path.expanduser(user_config_path)
    reject_unusable_config_dir(Path(edit_path).parent)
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
        full = args.all or not args.identifiers
        selected = [] if full else resolve_repos(args.identifiers, ctx.all_repositories)
        show_config(selected, user_config_path, full_config=full)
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

    if args.subcommand in ("delete", "ignore"):
        _change_entries(args, user_config_path)
        return

    if args.subcommand == "update":
        _update_default_configs(user_config_path)
        return

    print(f"Unknown config subcommand: {args.subcommand}")
    sys.exit(2)
