from __future__ import annotations

import argparse

from pkgmgr.core.credentials.rotation import DEFAULT_GRACE_HOURS, HANDLERS

from .github_readonly import add_github_readonly_subparser


def _positive_float(value: str) -> float:
    number = float(value)
    if number <= 0:
        raise argparse.ArgumentTypeError(f"must be positive, got {value}")
    return number


def _credential_parent() -> argparse.ArgumentParser:
    parent = argparse.ArgumentParser(add_help=False)
    parent.add_argument("name", choices=sorted(HANDLERS), help="Credential to rotate.")
    parent.add_argument(
        "target",
        nargs="?",
        help="github-secret: secret NAME; llm: PROVIDER (openai, anthropic, "
        "openrouter); docker: REGISTRY (docker.io, ghcr.io); provider-token: NAME "
        "(TELEGRAM_BOT_TOKEN, HETZNER_ROBOT_USER, HETZNER_ROBOT_PASSWORD).",
    )
    parent.add_argument(
        "--inventory-file",
        metavar="PATH",
        help="provider-token: YAML inventory file holding the credential.",
    )
    parent.add_argument(
        "--key",
        metavar="VAR",
        help="provider-token: key of the credential in that file (default: NAME).",
    )
    parent.add_argument(
        "--repo",
        dest="repos",
        action="append",
        default=[],
        metavar="OWNER/REPO",
        help="Repository whose GitHub secret is set (github-secret, llm); repeatable.",
    )
    parent.add_argument(
        "--root",
        metavar="DIR",
        help="Sweep .env and custom.env files under DIR (gh-cli, llm).",
    )
    parent.add_argument(
        "--force",
        action="store_true",
        help="start: replace a pending rotation; complete: run unverified, before the "
        "grace deadline or with stale env lines or unreadable paths left.",
    )
    return parent


def add_credentials_subparser(subparsers: argparse._SubParsersAction) -> None:
    credentials = subparsers.add_parser("credentials", help="Manage credentials.")
    credentials_sub = credentials.add_subparsers(
        dest="credentials_command", required=True
    )
    add_github_readonly_subparser(credentials_sub)
    rotate = credentials_sub.add_parser(
        "rotate",
        help="Rotate a credential with a guided start, verify and complete.",
        description=(
            "Guided credential rotation. start issues the new credential and keeps "
            "the old one usable; complete revokes the old one after the grace window "
            "and stamps <NAME>_LAST_ROTATED. Values are read from a hidden prompt "
            "or written by the tool itself, never taken from arguments or printed."
        ),
    )
    actions = rotate.add_subparsers(dest="rotate_action", required=True)
    list_parser = actions.add_parser(
        "list", help="List credentials, last rotation and pending state."
    )
    list_parser.add_argument(
        "--json", action="store_true", help="Print the rows as JSON."
    )

    parent = _credential_parent()
    _add_start_parser(actions, parent)
    actions.add_parser(
        "verify", parents=[parent], help="Check the new credential, by use if possible."
    )
    actions.add_parser(
        "complete",
        parents=[parent],
        help="Revoke the old credential and stamp the rotation.",
    )


def _add_start_parser(
    actions: argparse._SubParsersAction, parent: argparse.ArgumentParser
) -> None:
    start = actions.add_parser(
        "start", parents=[parent], help="Issue the new credential."
    )
    start.add_argument(
        "--grace-hours",
        type=_positive_float,
        metavar="H",
        help=f"Hours before complete is allowed (default: {DEFAULT_GRACE_HOURS:g}).",
    )
    start.add_argument(
        "--key-path",
        metavar="FILE",
        help="ssh: new key file (default: the standard ed25519 key name in ~/.ssh with today's date appended).",
    )
    start.add_argument(
        "--old-key",
        metavar="FILE",
        help="ssh: public key being replaced (default: the standard ed25519 public key in ~/.ssh).",
    )
    start.add_argument(
        "--app-url",
        metavar="URL",
        help="github-secret BOT_APP_*: settings URL of the GitHub App.",
    )
