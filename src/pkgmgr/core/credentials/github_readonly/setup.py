from __future__ import annotations

import os
import sys
import tempfile
import termios
from pathlib import Path
from typing import TextIO

from .checks import COMMAND
from .gh import HOST, api, env_token, gh, runtime_env, token_of
from .paths import operator_dir, owner_dir, store_root
from .readonly_proof import readonly_proof
from .report import Report
from .tokens import (
    FINE_GRAINED,
    PREFIXES,
    digest,
    kind,
    scope_verdict,
    unsupported,
    well_formed,
)

PROBE_PREFIX = ".github-readonly-probe-"
PROMPT = "read-only GitHub token (input hidden): "


def read_token(stream: TextIO) -> str:
    """
    Args:
        stream: standard input; a terminal reads with echo off.

    Returns:
        The stripped token text.
    """
    if not stream.isatty():
        return stream.read().strip()
    fd = stream.fileno()
    old = termios.tcgetattr(fd)
    hidden = termios.tcgetattr(fd)
    hidden[3] &= ~termios.ECHO
    print(PROMPT, end="", file=sys.stderr, flush=True)
    termios.tcsetattr(fd, termios.TCSADRAIN, hidden)
    try:
        return stream.readline().strip()
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)
        print(file=sys.stderr)


def tighten(config_dir: Path) -> None:
    for path in [config_dir, *config_dir.rglob("*")]:
        path.chmod(0o700 if path.is_dir() else 0o600)


def login(config_dir: Path, token: str) -> str:
    """
    Args:
        config_dir: the gh config dir to log in under.
        token: the token, passed on stdin only.

    Returns:
        The failure line of `gh auth login`, empty on success.
    """
    done = gh(
        config_dir,
        "auth",
        "login",
        "--hostname",
        HOST,
        "--with-token",
        "--insecure-storage",
        stdin=token + "\n",
    )
    if not done.returncode:
        return ""
    return f"gh auth login exit {done.returncode}: {done.stderr.strip()[:200]}"


def scope_problem(config_dir: Path, token: str) -> str:
    """
    Args:
        config_dir: the gh config dir the token is logged in under.
        token: the token to judge.

    Returns:
        Why gh there does not authenticate read-only, empty when it does;
        a fine-grained token's write permissions are probed directly, any
        other kind but classic is refused.
    """
    status, headers, _ = api(config_dir, "GET", "/rate_limit")
    if status != 200:
        return f"token probe /rate_limit: HTTP {status}"
    if kind(token) == FINE_GRAINED:
        return ""
    ok, text = scope_verdict(token, headers)
    return "" if ok else text


def served_problem(config_dir: Path, token: str) -> str:
    """
    Args:
        config_dir: the gh config dir the token was just logged in under.
        token: the pasted token.

    Returns:
        Why gh there does not answer with exactly the pasted read-only
        token, empty when it does.
    """
    if digest(token_of(config_dir)) != digest(token):
        return (
            f"gh answers with another token for {config_dir} "
            "(a keyring entry likely shadows it)"
        )
    return scope_problem(config_dir, token)


def _probe(token: str) -> str:
    """
    Returns:
        Why the token must not be stored, empty when it may; nothing of the
        probe stays on disk.
    """
    root = store_root()
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=PROBE_PREFIX, dir=root) as probe:
        return login(Path(probe), token) or served_problem(Path(probe), token)


def format_problem(token: str) -> str:
    """
    Args:
        token: the pasted text.

    Returns:
        Why it is no single fine-grained or classic PAT, empty when it is.
    """
    if not well_formed(token):
        return f"the input held no single token (length {len(token)})"
    if not token.startswith(PREFIXES):
        return unsupported(token)
    return ""


def operator_problem(token: str) -> tuple[str, bool]:
    """
    Args:
        token: the pasted token.

    Returns:
        Why it is refused as the operator's own token (empty when it is
        not), and whether the operator's login yields a token.
    """
    operator = env_token(runtime_env(operator_dir(), {}))
    if operator and digest(operator) == digest(token):
        return "this is the operator's own token (sha256 compared)", True
    return "", bool(operator)


def persist(owner: str, token: str, report: Report) -> int:
    """
    Args:
        owner: the lower-cased owner login.
        token: a token whose format and read-only proof already passed.
        report: the report receiving the lines.

    Returns:
        0 when gh in the owner's dir answers with exactly the token, else 1.
    """
    config_dir = owner_dir(owner)
    os.umask(0o077)
    problem = _probe(token)
    if problem:
        report.check(False, f"{problem}: nothing written")
        return 1
    config_dir.mkdir(mode=0o700, exist_ok=True)
    tighten(config_dir)
    problem = login(config_dir, token)
    tighten(config_dir)
    problem = problem or served_problem(config_dir, token)
    if problem:
        report.check(False, problem)
        return 1
    report.check(
        True,
        f"stored in {config_dir} (dir 0700, files 0600, length {len(token)}, "
        f"{kind(token)}, gh answers with it, sha256 compared)",
    )
    return 0


def run_setup(owner: str, stream: TextIO) -> int:
    """
    Args:
        owner: the lower-cased owner login.
        stream: where the token is read from, never a terminal here.

    Returns:
        0 when the token is stored, else 1.
    """
    report = Report()
    token = read_token(stream)
    refusal = format_problem(token)
    operator_found = False
    if not refusal:
        refusal, operator_found = operator_problem(token)
    if refusal:
        report.check(False, f"{refusal}: nothing written")
        return 1
    if not operator_found:
        report.line("WARN", f"the operator's login in {operator_dir()} yields no token")
    proof = readonly_proof(token, owner, [])
    if proof.problem:
        report.check(False, f"{proof.problem}: nothing written")
        return 1
    report.check(True, proof.summary)
    if persist(owner, token, report):
        return 1
    report.line("OK", f"then run: {COMMAND} check --owner {owner}")
    return 0
