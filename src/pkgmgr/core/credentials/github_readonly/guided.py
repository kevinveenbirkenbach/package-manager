from __future__ import annotations

import webbrowser
from typing import TextIO

from .checks import COMMAND, WARN_DAYS, run_check
from .gh import DBUS_ADDRESS, NO_KEYRING
from .paths import owner_dir
from .readonly_proof import ORG_PROBED, PROBED, readonly_proof
from .report import Report
from .setup import format_problem, operator_problem, persist, read_token

TOKEN_URL = "https://github.com/settings/personal-access-tokens/new"
TRIES = 3
READ_PERMISSIONS = (
    "Actions",
    "Commit statuses",
    "Contents",
    "Issues",
    "Metadata",
    "Pull requests",
)


def _say(*lines: str) -> None:
    print("\n".join(lines), flush=True)


def _open(url: str) -> bool:
    try:
        return webbrowser.open(url)
    except webbrowser.Error:
        return False


def _introduce(owner: str) -> None:
    _say(
        f"This stores a GitHub token for {owner} that GitHub proves to lack the "
        "probed write permissions.",
        f"Every `{COMMAND} gh` call for a repository of {owner} reads GitHub "
        "with it: code, issues, pull requests, CI runs, logs and artifacts.",
        "Setup stores it only once GitHub proves it lacks write permission "
        f"for {PROBED}; when {owner} is an organization also for {ORG_PROBED}.",
        f"GitHub proves that on a private repository of {owner} you administer.",
        f"It stays in {owner_dir(owner)}, readable by you only.",
        "",
    )
    where = "opened in your browser" if _open(TOKEN_URL) else "open it in a browser"
    _say(
        f"Create the token at {TOKEN_URL} ({where}):",
        f"  Resource owner: {owner}",
        "  Expiration: 90 days",
        f"  Repository access: All repositories (of {owner})",
        f"  Repository permissions, each Read-only: {', '.join(READ_PERMISSIONS)}",
        f"  Organization permissions: none (when {owner} is an organization, "
        f"grant none of {ORG_PROBED} or any other)",
        "  Account permissions: none",
        "  Nothing else: no write access.",
        "Then generate it, copy it and paste it below.",
        "",
    )


def _rejection(owner: str, token: str) -> str:
    """
    Args:
        owner: the lower-cased owner login.
        token: the pasted text.

    Returns:
        Why the paste cannot be stored, in plain words, empty when it can.
    """
    problem = format_problem(token)
    if problem:
        return (
            f"That does not look like a token ({problem}). A fine-grained token "
            "starts with github_pat_, a classic one with ghp_. Copy the whole "
            "token and paste it again."
        )
    problem, _ = operator_problem(token)
    if problem:
        return (
            "That is the token of your own gh login, which can write. Your "
            "clipboard probably still holds it: copy the new read-only token "
            "and paste it again."
        )
    proof = readonly_proof(token, owner, [])
    if proof.writable:
        return (
            "GitHub did not prove that this token lacks write permission for "
            f"{', '.join(proof.writable)}. It is probably a different key from "
            "the clipboard, not the read-only one you just created. Copy the "
            "new token and paste it again."
        )
    if proof.problem:
        return (
            "GitHub did not prove this token lacks the probed write permissions "
            f"({proof.problem}). Make "
            f"sure it is the new token for {owner} and paste it again."
        )
    return ""


def _pasted(owner: str, stream: TextIO) -> str:
    """
    Returns:
        The first pasted token that passes the format check and the
        read-only proof, empty after TRIES failed pastes.
    """
    for attempt in range(1, TRIES + 1):
        token = read_token(stream)
        rejection = _rejection(owner, token)
        if not rejection:
            return token
        left = TRIES - attempt
        _say(rejection, f"{left} tries left." if left else "No tries left.", "")
    return ""


def run_guided(owner: str, stream: TextIO) -> int:
    """
    Args:
        owner: the lower-cased owner login.
        stream: the terminal the token is pasted into, echo off.

    Returns:
        0 when the token is stored and the check of owner passes, else 1.
    """
    _introduce(owner)
    token = _pasted(owner, stream)
    if not token:
        _say("Nothing was stored.")
        return 1
    if persist(owner, token, Report()):
        _say(
            "",
            f"Nothing usable was stored for {owner}: the FAIL line above names "
            "the cause. When a keyring entry shadows the token, set "
            f"{DBUS_ADDRESS}={NO_KEYRING} for gh or log your own gh in again "
            "with --insecure-storage, then run setup again.",
        )
        return 1
    _say("", f"Stored. Checking {owner} now:")
    return run_check([owner], [], WARN_DAYS)
