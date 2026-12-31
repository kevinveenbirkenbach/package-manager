from __future__ import annotations

import os
import re
import signal
import subprocess
from collections.abc import Iterable, Mapping
from contextlib import suppress
from urllib.parse import unquote, urlsplit

from pkgmgr.actions.repository._trusted import (
    TRUSTED_FLAGS,
    tgit,
    trusted_env,
    trusted_repo,
)
from pkgmgr.core.git import GitRunError, run
from pkgmgr.core.git.urls import url_allowed
from pkgmgr.core.remote_provisioning.github_rules import api_headers, user_login
from pkgmgr.core.remote_provisioning.http.client import HttpClient
from pkgmgr.core.remote_provisioning.http.errors import HttpError
from pkgmgr.core.text import visible

TIMEOUT_S = 15
GREETING = re.compile(r"^Hi (\S+)! You've successfully authenticated", re.MULTILINE)
KEY_TAKEN = "Server accepts key: "
PASSWORD = re.compile(r"^password=(\S+)$", re.MULTILINE)
NO_QUESTION = {
    "GIT_TERMINAL_PROMPT": "0",
    "GIT_ASKPASS": "/bin/false",
    "GCM_INTERACTIVE": "never",
}
SSH_OPTIONS = (
    "-Tv",
    *("-o", "BatchMode=yes"),
    *("-o", "ConnectTimeout=10"),
    *("-o", "ControlMaster=no"),
)
OTHER_SSH = ("GIT_SSH", "GIT_SSH_COMMAND")
HEADER = r"http\.(.*\.)?extraheader\n"
REWRITE = r"url\..*\.(push)?insteadof\n"
SIGN_IN = re.compile(rf"core\.(sshcommand|askpass)\n|credential\.|{HEADER}|{REWRITE}")


def account_of(http: HttpClient, token: str) -> str:
    """
    Args:
        http: the client.
        token: a token of GitHub.

    Returns:
        The login of its user, empty when GitHub does not name one.
    """
    try:
        return visible(user_login(http, api_headers(token)))
    except (HttpError, ValueError, LookupError, TypeError, RecursionError):
        return ""


def _said(command: Iterable[str], cwd: str, typed: str = "") -> str:
    """
    Args:
        command: a program and its arguments.
        cwd: where it runs, with the environment of a push that asks nobody.
        typed: what it reads.

    Returns:
        What it prints, empty when it takes longer than TIMEOUT_S. No Ctrl-C reaches
        it there, so it is stopped when one comes meanwhile.
    """
    with subprocess.Popen(
        [*command],
        cwd=cwd,
        env=trusted_env(NO_QUESTION),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    ) as process:
        try:
            said, _ = process.communicate(typed.encode(), timeout=TIMEOUT_S)
        except BaseException as stop:
            with suppress(OSError):
                os.killpg(process.pid, signal.SIGKILL)
            if isinstance(stop, subprocess.TimeoutExpired):
                return ""
            raise
    return said.decode("utf-8", "replace")


def _of_the_key(url: str, tdir: str) -> str:
    """
    Args:
        url: an ssh address of a repository on GitHub.
        tdir: a repository without a config of its own.

    Returns:
        The account that GitHub greets for the ssh key that git uses there, empty
        when ssh passed over a key that GitHub takes: it has a passphrase, and a
        push asks for that. A deploy key belongs to a repository instead of a user.
    """
    if "://" in url:
        parts = urlsplit(url)
        user, host = unquote(parts.username or ""), parts.hostname or ""
        port = ("-p", str(parts.port)) if parts.port else ()
        server = f"{user}@{host}" if user else host
    else:
        server, port = url.partition(":")[0], ()
    try:
        ssh = tgit(tdir, "config", "--get", "core.sshCommand")
    except GitRunError:
        ssh = "ssh"
    shell = ("sh", "-c", f'{ssh} "$@"', ssh)
    said = _said((*shell, *SSH_OPTIONS, *port, server), tdir)
    greeting = GREETING.search(said)
    if not greeting or said.count(KEY_TAKEN) > 1:
        return ""
    name = visible(greeting[1])
    return f"the deploy key of {name}" if "/" in name else name


def _of_the_password(http: HttpClient, url: str, tdir: str) -> str:
    """
    Args:
        http: the client.
        url: an https address of a repository on GitHub.
        tdir: a repository without a config of its own.

    Returns:
        The login of the user whose token git sends there.
    """
    password = unquote(urlsplit(url).password or "")
    if not password:
        git = ("git", f"--git-dir={tdir}", *TRUSTED_FLAGS)
        filled = _said((*git, "credential", "fill"), tdir, f"url={url}\n\n")
        found = PASSWORD.search(filled)
        password = found[1] if found else ""
    return account_of(http, password) if password else ""


def _folders(env: Mapping[str, str]) -> tuple[str, str]:
    """
    Args:
        env: the environment of a git.

    Returns:
        Where it looks for the config and the passwords of the user.
    """
    home = env.get("HOME", "")
    return home, env.get("XDG_CONFIG_HOME") or os.path.join(home, ".config")


def _sign_in(cwd: str, tdir: str) -> list[str]:
    """
    Args:
        cwd: any directory inside the checkout.
        tdir: a repository without a config of its own.

    Returns:
        What the config of git says about the address of a server and about signing
        in there.

    Raises:
        LookupError: the checkout or the shell has another way than a repository
            without a config of its own. A release signs in as that one does, and a
            plain push as the checkout does.
    """
    if _folders(os.environ) != _folders(trusted_env({})):
        raise LookupError("two folders of the user")
    everything = ("config", "-z", "--list")
    listed = (run([*everything], cwd=cwd), tgit(tdir, *everything))
    here, trusted = (
        [entry for entry in text.split("\0") if SIGN_IN.match(entry)] for text in listed
    )
    if here != trusted:
        raise LookupError("two ways to sign in")
    return trusted


def _goes_past(url: str, sign_in: list[str]) -> bool:
    """
    Args:
        url: an address of a repository on GitHub.
        sign_in: what _sign_in gives.

    Returns:
        Whether git goes to another address instead, or signs in at this one before
        it asks a credential helper.
    """
    if any(
        re.match(REWRITE, entry) and url.startswith(entry.partition("\n")[2])
        for entry in sign_in
    ):
        return True
    return url.startswith("https://") and (
        any(re.match(HEADER, entry) for entry in sign_in)
        or os.path.exists(os.path.expanduser("~/.netrc"))
    )


def push_account(http: HttpClient, url: str, cwd: str) -> str:
    """
    Args:
        http: the client.
        url: an address of a repository on GitHub that a push goes to.
        cwd: any directory inside the checkout.

    Returns:
        The account as which GitHub knows whoever pushes there, empty when nobody
        can tell without a question to the user. That is so as well when the
        checkout or the shell signs in another way than the global config of git
        says, because not every push takes that one.
    """
    if not url_allowed(url) or any(map(os.environ.get, OTHER_SSH)):
        return ""
    try:
        with trusted_repo(cwd) as tdir:
            if _goes_past(url, _sign_in(cwd, tdir)):
                return ""
            if url.startswith("https://"):
                return _of_the_password(http, url, tdir)
            return _of_the_key(url, tdir)
    except (GitRunError, OSError, LookupError, UnicodeDecodeError):
        return ""
