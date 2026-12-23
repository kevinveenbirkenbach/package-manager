from __future__ import annotations

import argparse

from pkgmgr.cli.output.helptext import ExamplesHelpFormatter, examples
from pkgmgr.core.credentials.rotation import DEFAULT_GRACE_HOURS, HANDLERS

from .github_readonly import add_github_readonly_subparser


def _positive_float(value: str) -> float:
    """
    Args:
        value: the text given for --grace-hours.

    Returns:
        The number, when it is above 0.

    Raises:
        argparse.ArgumentTypeError: the number is 0 or below.
    """
    number = float(value)
    if number <= 0:
        raise argparse.ArgumentTypeError(f"must be positive, got {value}")
    return number


def _credential_parent() -> argparse.ArgumentParser:
    """
    Returns:
        The arguments that start, verify and complete share: the
        credential, its target and where its copies live.
    """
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
    """
    Args:
        subparsers: the top-level subparsers that get ``credentials``.
    """
    credentials = subparsers.add_parser(
        "credentials",
        help=(
            "Store read-only GitHub tokens and replace credentials step by "
            "step: github-readonly, rotate."
        ),
        description=(
            "github-readonly keeps one GitHub token per owner and stores it "
            "only after proving that it lacks the probed write permissions. "
            "rotate replaces a credential in guided steps."
        ),
    )
    credentials_sub = credentials.add_subparsers(
        dest="credentials_command",
        title="subcommands",
        metavar="<subcommand>",
        required=True,
    )
    add_github_readonly_subparser(credentials_sub)
    _add_rotate_parser(credentials_sub)


def _add_rotate_parser(credentials_sub: argparse._SubParsersAction) -> None:
    """
    Args:
        credentials_sub: the subparsers of ``credentials`` that get rotate.
    """
    rotate = credentials_sub.add_parser(
        "rotate",
        help=(
            "Replace a credential in three guided steps: start, verify, "
            "complete. complete revokes the old one."
        ),
        description=(
            "Guided credential rotation. start issues the new credential and "
            "keeps the old one usable; complete revokes the old one after the "
            "grace window and records the rotation date. gh-cli and "
            "provider-token are different: their start already ends the old "
            "value. Values are read from a hidden prompt or written by the "
            "tool itself, never taken from arguments or printed."
        ),
        epilog=examples(
            "pkgmgr credentials rotate list",
            "pkgmgr credentials rotate start ssh",
            "pkgmgr credentials rotate verify ssh",
            "pkgmgr credentials rotate complete ssh",
        ),
        formatter_class=ExamplesHelpFormatter,
    )
    actions = rotate.add_subparsers(
        dest="rotate_action",
        title="subcommands",
        metavar="<subcommand>",
        required=True,
    )
    _add_list_parser(actions)
    parent = _credential_parent()
    _add_start_parser(actions, parent)
    _add_verify_parser(actions, parent)
    _add_complete_parser(actions, parent)


def _add_list_parser(actions: argparse._SubParsersAction) -> None:
    """
    Args:
        actions: the subparsers of ``rotate`` that get list.
    """
    list_summary = (
        "List the credentials with their last rotation and any pending one. Reads only."
    )
    list_parser = actions.add_parser(
        "list", help=list_summary, description=list_summary
    )
    list_parser.add_argument(
        "--json", action="store_true", help="Print the rows as JSON."
    )


def _add_verify_parser(
    actions: argparse._SubParsersAction, parent: argparse.ArgumentParser
) -> None:
    """
    Args:
        actions: the subparsers of ``rotate`` that get verify.
        parent: the parser with the arguments every rotation step shares.
    """
    actions.add_parser(
        "verify",
        parents=[parent],
        help=(
            "Check the new credential as far as its provider allows; changes "
            "no credential and records the result."
        ),
        description=(
            "Check the new credential of a started rotation. Most credentials "
            "are tried against their provider. pypi is only compared with the "
            "keyring entry, because PyPI offers no token check; llm and "
            "github-secret are checked by the keyring entry and the update "
            "time of the GitHub secret. No credential changes. The result "
            "is saved in the rotation state: `complete` needs a passed "
            "check, and a failed check withdraws an earlier pass."
        ),
    )


def _add_complete_parser(
    actions: argparse._SubParsersAction, parent: argparse.ArgumentParser
) -> None:
    """
    Args:
        actions: the subparsers of ``rotate`` that get complete.
        parent: the parser with the arguments every rotation step shares.
    """
    actions.add_parser(
        "complete",
        parents=[parent],
        help=(
            "Revoke the old credential, unless start ended it already, and "
            "record the rotation date."
        ),
        description=(
            "Finish a rotation after its grace window: revoke the old "
            "credential, which then stops working, and record the rotation "
            "date. For gh-cli and provider-token start ended the old value "
            "already, so complete only checks or asks for a confirmation. A "
            "rotation that never passed verify is refused unless --force is "
            "given."
        ),
    )


def _add_start_parser(
    actions: argparse._SubParsersAction, parent: argparse.ArgumentParser
) -> None:
    """
    Args:
        actions: the subparsers of ``credentials rotate`` that get
            ``start``.
        parent: the arguments shared with verify and complete.
    """
    start = actions.add_parser(
        "start",
        parents=[parent],
        help=(
            "Issue the new credential and store it where the old one is "
            "used; the old one keeps working, except for gh-cli and "
            "provider-token."
        ),
        description=(
            "Issue the new credential, store it where the old one is used, "
            "and verify it. The old credential keeps working until complete. "
            "Two credentials are different: gh-cli revokes every gh token "
            "first, and provider-token ends the old value at the provider. "
            "Steps that need a terminal, such as gh auth login, ssh-keygen "
            "and gpg, refuse to run without one."
        ),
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
