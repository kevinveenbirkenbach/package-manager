from __future__ import annotations

import io
import os
import shutil
import subprocess
import sys
from contextlib import nullcontext, redirect_stderr
from pathlib import Path
from typing import Any

import yaml

from pkgmgr.actions.config.add import config_add
from pkgmgr.actions.config.init import config_init
from pkgmgr.actions.config.show import show_config
from pkgmgr.cli.context import CLIContext
from pkgmgr.cli.errors import fail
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
      SystemExit: with code 1 when the file cannot be read, is not valid
        YAML or UTF-8, or does not hold a mapping.
    """
    try:
        return load_user_config(user_config_path) or {"repositories": []}
    except (OSError, UnicodeDecodeError, yaml.YAMLError, TypeError) as error:
        fail(
            f"config: cannot read the user config: {error} Nothing was "
            f"changed. Fix {user_config_path} in an editor; it must hold a "
            "mapping with the key `repositories`.",
            1,
        )


def _entry_id(entry: dict[str, Any]) -> str:
    return f"{entry.get('provider')}/{entry.get('account')}/{entry.get('repository')}"


def _explicit_identifiers(args, subcommand: str) -> list[str]:
    """
    Args:
        args: the parsed arguments of ``config delete`` or ``config ignore``.
        subcommand: the subcommand, for the message.

    Returns:
        The identifiers given on the command line.

    Raises:
        SystemExit: with code 2 when --all or no identifier was given.
    """
    if args.all or not args.identifiers:
        fail(
            f"config {subcommand}: name each entry by its identifier; --all is "
            "not accepted here. `pkgmgr config show` prints the config.",
            2,
        )
    return args.identifiers


def _matching_entries(
    identifiers: list[str], user_config: dict[str, Any], subcommand: str, path: str
) -> list[dict[str, Any]]:
    """
    Args:
        identifiers: the identifiers given on the command line.
        user_config: the loaded user config.
        subcommand: the subcommand, for the message.
        path: the user config path, for the message.

    Returns:
        The user config entries the identifiers name.

    Raises:
        SystemExit: with code 1 when no entry matches.
    """
    entries = resolve_repos(identifiers, user_config.get("repositories", []))
    if not entries:
        fail(
            f"config {subcommand}: no entry of {path} matches "
            f"{', '.join(identifiers)}; nothing was changed. `pkgmgr config "
            "show` prints the config, which also holds the defaults that "
            "this command cannot change.",
            1,
        )
    return entries


def _delete_entries(
    identifiers: list[str], user_config_path: str, preview: bool = False
) -> None:
    """
    Args:
        identifiers: the repositories to drop from the user config.
        user_config_path: the user config, loaded and saved here while the
            caller holds its lock.
        preview: print the entries that would be deleted and save nothing.

    Raises:
        SystemExit: with code 1 when no entry matches.
    """
    user_config = _load_user_config(user_config_path)
    repos = user_config.get("repositories", [])
    to_delete = _matching_entries(identifiers, user_config, "delete", user_config_path)
    if preview:
        for entry in to_delete:
            print(f"[Preview] Would delete {_entry_id(entry)} from user config.")
        return
    user_config["repositories"] = [entry for entry in repos if entry not in to_delete]
    save_user_config(user_config, user_config_path)
    print(f"Deleted {len(to_delete)} entries from user config.")


def _set_ignore(
    identifiers: list[str], ignore: bool, user_config_path: str, preview: bool = False
) -> None:
    """
    Args:
        identifiers: the repositories whose ignore flag is set.
        ignore: the new value of the flag.
        user_config_path: the user config, loaded and saved here while the
            caller holds its lock.
        preview: print the change and save nothing.

    Raises:
        SystemExit: with code 1 when no entry matches.
    """
    user_config = _load_user_config(user_config_path)
    matching = _matching_entries(identifiers, user_config, "ignore", user_config_path)
    keys = {
        (mod.get("provider"), mod.get("account"), mod.get("repository"))
        for mod in matching
    }
    for entry in user_config["repositories"]:
        key = (entry.get("provider"), entry.get("account"), entry.get("repository"))
        if key not in keys:
            continue
        if preview:
            print(f"[Preview] Would set ignore for {key} to {ignore}")
            continue
        entry["ignore"] = ignore
        print(f"Set ignore for {key} to {entry['ignore']}")
    if not preview:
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
    """
    Args:
        user_config_path: the user config opened in nano; its directory is
            created when missing.

    Raises:
        SystemExit: with nano's exit code when it is not 0, or with code 1
            when nano is not installed.
    """
    edit_path = os.path.expanduser(user_config_path)
    edit_dir = os.path.dirname(edit_path)
    if edit_dir:
        os.makedirs(edit_dir, exist_ok=True)
    try:
        returncode = subprocess.call(["nano", edit_path])
    except FileNotFoundError:
        fail(
            "config edit: the editor nano is not installed. Install nano, or "
            f"open {edit_path} in another editor.",
            1,
        )
    if returncode != 0:
        sys.exit(returncode)


def _show(args, ctx: CLIContext) -> None:
    """
    Args:
        args: the parsed ``config show`` arguments.
        ctx: the CLI context with the user config path and every repository
            of the merged config.

    Raises:
        SystemExit: with code 1 when identifiers were given and none names a
            repository of the config.
    """
    user_config_path = ctx.user_config_path
    if args.all or (not args.identifiers):
        show_config([], user_config_path, full_config=True)
        return
    user_config = _load_user_config(user_config_path)
    selected = resolve_repos(args.identifiers, user_config.get("repositories", []))
    if selected:
        show_config(selected, user_config_path, full_config=False)
        return
    named = ", ".join(args.identifiers)
    with redirect_stderr(io.StringIO()):
        from_defaults = resolve_repos(args.identifiers, ctx.all_repositories)
    if not from_defaults:
        fail(
            f"config show: no repository of the config matches {named}. "
            "`pkgmgr config show` without an identifier prints the whole "
            "config.",
            1,
        )
    print(
        f"[WARN] config show: {named} comes from a default file, so "
        f"{user_config_path} has no entry to print. `pkgmgr config show` "
        "without an identifier prints the whole config, the defaults "
        "included.",
        file=sys.stderr,
    )


def _write_entries(args, user_config_path: str) -> None:
    """
    Args:
        args: the parsed ``config delete`` or ``config ignore`` arguments.
        user_config_path: the user config; a dry run reads it without the
            lock, a write holds the lock from load to save.

    Raises:
        SystemExit: with code 2 without identifiers, 1 when none matches.
    """
    identifiers = _explicit_identifiers(args, args.subcommand)
    preview = getattr(args, "preview", False)
    with nullcontext() if preview else user_config_lock(user_config_path):
        if args.subcommand == "delete":
            _delete_entries(identifiers, user_config_path, preview)
        else:
            _set_ignore(identifiers, args.set == "true", user_config_path, preview)


def handle_config(args, ctx: CLIContext) -> None:
    """
    Args:
        args: the parsed ``pkgmgr config`` arguments.
        ctx: the CLI context with the user config path.

    Raises:
        SystemExit: with code 2 on a usage error, 1 when the subcommand
            failed, or the editor's exit code.
    """
    user_config_path = ctx.user_config_path

    if args.subcommand == "show":
        _show(args, ctx)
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
        _write_entries(args, user_config_path)
        return

    if args.subcommand == "update":
        _update_default_configs(user_config_path)
        return

    fail(f"config: unknown subcommand {args.subcommand}", 2)
