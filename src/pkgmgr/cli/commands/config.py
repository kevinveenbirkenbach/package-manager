from __future__ import annotations

import os
import subprocess
import sys
from contextlib import nullcontext
from pathlib import Path
from typing import Any

from pkgmgr.actions.config.add import _flags_given, _load_user_config, config_add
from pkgmgr.actions.config.init import config_init
from pkgmgr.actions.config.show import show_config
from pkgmgr.cli.context import CLIContext
from pkgmgr.cli.output.errors import fail
from pkgmgr.core.config.load import reject_unusable_config_dir
from pkgmgr.core.config.save import save_user_config, user_config_lock
from pkgmgr.core.lazy import lazy
from pkgmgr.core.lock import write_atomic
from pkgmgr.core.repository.resolve import resolve_repos

add_items = lazy("pkgmgr.actions.config.items", "add_items")


def _key(entry: dict[str, Any]) -> tuple[Any, Any, Any]:
    return entry.get("provider"), entry.get("account"), entry.get("repository")


def _user_entries(args, user_config: dict[str, Any], path: str) -> list[dict[str, Any]]:
    """
    Args:
        args: the parsed arguments of ``config delete`` or ``config ignore``.
        user_config: the loaded user config.
        path: where it lies, for the message.

    Returns:
        The entries of the user config that the identifiers name.

    Raises:
        SystemExit: with code 2 when an identifier names none of them or several.
    """
    try:
        return resolve_repos(args.identifiers, user_config["repositories"])
    except SystemExit:
        print(
            f"config {args.subcommand} changes only the entries of {path}, not "
            "those of the default files.",
            file=sys.stderr,
        )
        raise


def _delete_entries(args, user_config_path: str, preview: bool) -> None:
    """
    Args:
        args: the parsed ``config delete`` arguments with the entries to drop.
        user_config_path: the user config, loaded and saved here while the
            caller holds its lock.
        preview: only name the entries.

    Raises:
        SystemExit: as _user_entries raises it.
    """
    user_config = _load_user_config(user_config_path)
    repos = user_config["repositories"]
    to_delete = _user_entries(args, user_config, user_config_path)
    if preview:
        for entry in to_delete:
            name = "/".join(map(str, _key(entry)))
            print(f"[PREVIEW] Would delete {name} from the user config.")
        return
    user_config["repositories"] = [entry for entry in repos if entry not in to_delete]
    save_user_config(user_config, user_config_path)
    print(f"Deleted {len(to_delete)} entries from user config.")


def _set_ignore(args, user_config_path: str, preview: bool) -> None:
    """
    Args:
        args: the parsed ``config ignore`` arguments with the entries and the new
            value of their ignore flag.
        user_config_path: the user config, loaded here and saved if a flag
            changed, while the caller holds its lock.
        preview: only name the entries.

    Raises:
        SystemExit: as _user_entries raises it.
    """
    user_config = _load_user_config(user_config_path)
    keys = {_key(e) for e in _user_entries(args, user_config, user_config_path)}
    ignore = args.set == "true"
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
        args: the parsed arguments of ``config delete`` or ``config ignore``.
        user_config_path: the user config, which --preview and --list leave as
            it is.

    Raises:
        SystemExit: with code 2 when no entry is named, or as _user_entries
            raises it.
    """
    if args.all or not args.identifiers:
        fail(
            f"config {args.subcommand}: name each entry by its identifier; --all is "
            "not accepted here. Nothing was changed. `pkgmgr config show` prints "
            "the config.",
            2,
        )
    preview = args.preview or args.list
    change = _delete_entries if args.subcommand == "delete" else _set_ignore
    with nullcontext() if preview else user_config_lock(user_config_path):
        change(args, user_config_path, preview)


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
    """
    Args:
        user_config_path: the user config opened in nano; its directory is
            created when missing.

    Raises:
        SystemExit: with nano's exit code when it is not 0, or with code 1
            when nano is not installed.
    """
    edit_path = os.path.expanduser(user_config_path)
    try:
        reject_unusable_config_dir(Path(edit_path).parent)
    except OSError as error:
        fail(f"config edit: {error}", 1)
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


def _add(args, ctx: CLIContext) -> None:
    """
    Args:
        args: the parsed arguments of ``config add``.
        ctx: the CLI context.

    Raises:
        SystemExit: with code 2 when addresses or folders come with a flag of
            one entry, or --preview without them; else as add_items or
            config_add raises it.
    """
    if args.items and _flags_given(args):
        fail(
            "config add: name addresses and folders, or describe one repository "
            "with flags, not both. Nothing was added.",
            2,
        )
    if args.preview and not args.items:
        fail(
            "config add: --preview needs an address or a folder. Nothing was added.", 2
        )
    if args.items:
        add_items(args.items, ctx.config_merged, ctx.user_config_path, args.preview)
        return
    config_add(args, ctx.config_merged, ctx.user_config_path)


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
        full = args.all or not args.identifiers
        selected = [] if full else resolve_repos(args.identifiers, ctx.all_repositories)
        show_config(selected, user_config_path, full_config=full)
        return

    if args.subcommand == "add":
        _add(args, ctx)
        return

    if args.subcommand == "edit":
        _edit_user_config(user_config_path)
        return

    if args.subcommand == "init":
        with user_config_lock(user_config_path):
            config_init(
                _load_user_config(user_config_path),
                ctx.config_merged,
                user_config_path,
            )
        return

    if args.subcommand in ("delete", "ignore"):
        _change_entries(args, user_config_path)
        return

    if args.subcommand == "update":
        _update_default_configs(user_config_path)
        return

    fail(f"config: unknown subcommand {args.subcommand}", 2)
