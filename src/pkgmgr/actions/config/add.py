from __future__ import annotations

import sys
from argparse import Namespace
from typing import Any, NoReturn

from pkgmgr.core.config.load import _repo_key, load_user_config
from pkgmgr.core.config.save import save_user_config, user_config_lock
from pkgmgr.core.git.urls import holds_password, without_secrets
from pkgmgr.core.prompt import ask, confirmed
from pkgmgr.core.repository.identifier import full_identifier

REQUIRED_FIELDS = ("provider", "account", "repository")
OPTIONAL_FIELDS = ("command", "description", "replacement", "alias")


def _load_user_config(user_config_path: str) -> dict[str, Any]:
    """
    Args:
        user_config_path: Path of the user config file.

    Returns:
        The parsed user config with a ``repositories`` list.

    Raises:
        OSError, UnicodeDecodeError, yaml.YAMLError, TypeError: As
            load_user_config raises them for an unusable or invalid config.
    """
    user_config = load_user_config(user_config_path)
    user_config.setdefault("repositories", [])
    return user_config


def _append_entry(
    user_config: dict[str, Any], entry: dict[str, Any], user_config_path: str
) -> None:
    """
    Args:
        user_config: Loaded user config to extend.
        entry: Repository entry to append.
        user_config_path: Path the extended config is saved to.
    """
    user_config["repositories"].append(entry)
    save_user_config(user_config, user_config_path)


def _fail(code: int, message: str) -> NoReturn:
    """
    Args:
        code: Process exit status.
        message: Text written to stderr before exiting.
    """
    print(message, file=sys.stderr)
    sys.exit(code)


def _flags_given(args: Namespace) -> bool:
    """
    Args:
        args: Parsed ``config add`` arguments.

    Returns:
        True when any entry flag was passed, even with an empty value.
    """
    fields = REQUIRED_FIELDS + OPTIONAL_FIELDS
    return (
        args.entry_ignore
        or args.entry_no_command
        or any(getattr(args, f"entry_{key}") is not None for key in fields)
    )


def _flag_entry(args: Namespace) -> dict[str, Any]:
    """
    Args:
        args: Parsed ``config add`` arguments.

    Returns:
        The entry built from the given flags: empty required fields are left
        out, optional fields passed empty are kept to override a lower layer,
        except an empty command, which stays out so the command is
        auto-detected; --no-command writes command: null.
    """
    given = {
        key: value.strip()
        for key in REQUIRED_FIELDS + OPTIONAL_FIELDS
        if (value := getattr(args, f"entry_{key}")) is not None
    }
    if given.get("command") == "":
        del given["command"]
    entry: dict[str, Any] = {
        key: given[key] for key in REQUIRED_FIELDS if given.get(key)
    }
    entry.update((key, given[key]) for key in OPTIONAL_FIELDS if key in given)
    if args.entry_no_command:
        entry["command"] = None
    if args.entry_ignore:
        entry["ignore"] = True
    return entry


def _refuse_addresses(entry: dict[str, Any]) -> None:
    """
    Args:
        entry: New entry that was typed field by field.

    Raises:
        SystemExit: Status 2 when a name is an address, which may carry a
            password, or another field holds one with a user or a password. The
            message repeats nothing.
    """
    for key in REQUIRED_FIELDS + OPTIONAL_FIELDS:
        value = entry.get(key) or ""
        is_address = "://" in value or without_secrets(value) != value
        if is_address and key == "replacement":
            _fail(
                2,
                "config add: the replacement is host and path alone, such as "
                "gitlab.com/alice/mytool. Nothing was changed.",
            )
        if is_address and key in (*REQUIRED_FIELDS, "alias"):
            _fail(
                2,
                f"config add: the {key} is one name, not an address. Nothing was "
                "changed. To add an address run `pkgmgr config add ADDRESS`.",
            )
        if holds_password(value):
            _fail(
                2,
                f"config add: the {key} holds an address with a user or a password. "
                "Nothing was changed.",
            )


def _add_flag_entry(entry: dict[str, Any], user_config_path: str) -> None:
    """
    Args:
        entry: Repository entry built from flags.
        user_config_path: Path of the user config file.

    Raises:
        SystemExit: Status 2 when a required flag is missing or a value holds an
            address that _refuse_addresses refuses, status 1 when the entry already exists.
    """
    missing = [f"--{key}" for key in REQUIRED_FIELDS if key not in entry]
    if missing:
        _fail(2, f"config add: missing {', '.join(missing)}")
    _refuse_addresses(entry)
    with user_config_lock(user_config_path):
        user_config = _load_user_config(user_config_path)
        if any(_repo_key(e) == _repo_key(entry) for e in user_config["repositories"]):
            _fail(1, f"config add: {full_identifier(entry)} already exists")
        _append_entry(user_config, entry, user_config_path)


def config_add(args: Namespace, config, user_config_path: str) -> None:
    """
    Args:
        args: Parsed ``config add`` arguments.
        config: Merged configuration passed to the interactive flow.
        user_config_path: Path of the user config file.

    Raises:
        SystemExit: Status 2 without flags outside a terminal, or as raised
            by the flag path or the interactive flow.
    """
    if args.entry_no_command and args.entry_command:
        _fail(2, "config add: --command and --no-command exclude each other")
    if _flags_given(args):
        _add_flag_entry(_flag_entry(args), user_config_path)
        return
    if not sys.stdin.isatty():
        _fail(
            2,
            "config add needs an address, a folder, or --provider, --account and "
            "--repository when not run in a terminal",
        )
    interactive_add(config, user_config_path)


def _ask_command() -> dict[str, str | None]:
    """
    Returns:
        {"command": <name>} for a typed command, {"command": None} when the
        user declares the repository has none, {} to auto-detect it.
    """
    command = ask("Command (optional, leave blank to auto-detect): ")
    if command:
        return {"command": command}
    absent = confirmed("Does this repository have no command at all?")
    return {"command": None} if absent else {}


def interactive_add(config, USER_CONFIG_PATH: str):
    """
    Interactively prompt the user to add a new repository entry to the user config.

    Raises:
        SystemExit: Status 1 when the user does not confirm the entry, status 2
            when an answer holds an address that _refuse_addresses refuses.
        EOFError: The input is closed before every question is answered.
    """
    print("Adding a new repository configuration entry.")
    new_entry = {}
    new_entry["provider"] = ask("Provider (e.g., github.com): ")
    new_entry["account"] = ask("Account (e.g., yourusername): ")
    new_entry["repository"] = ask("Repository name (e.g., mytool): ")
    _refuse_addresses(new_entry)
    new_entry.update(_ask_command())
    new_entry["description"] = ask("Description (optional): ")
    new_entry["replacement"] = ask("Replacement (optional): ")
    new_entry["alias"] = ask("Alias (optional): ")
    _refuse_addresses(new_entry)
    if confirmed("Ignore this entry?"):
        new_entry["ignore"] = True

    print("\nNew entry:")
    for key, value in new_entry.items():
        if value != "":
            print(f"{key}: {value}")
    if not confirmed("Add this entry to user config?"):
        _fail(1, "config add: the entry was not added, nothing was changed")
    with user_config_lock(USER_CONFIG_PATH):
        _append_entry(_load_user_config(USER_CONFIG_PATH), new_entry, USER_CONFIG_PATH)
