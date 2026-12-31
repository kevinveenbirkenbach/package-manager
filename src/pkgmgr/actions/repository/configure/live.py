from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any

from pkgmgr.core.git.urls import parse_repo_from_git_url
from pkgmgr.core.remote_provisioning.github_rules import GITHUB_HOST, leads_to_github

GH_API = ("gh", "api", "--hostname", GITHUB_HOST)
GH_GET = (*GH_API, "--method", "GET")
_STATUS = re.compile(r"HTTP (\d{3})")


class LiveError(RuntimeError):
    pass


class Unreadable(LiveError):
    pass


def origin_slug(repo_dir: Path) -> str:
    """
    Args:
        repo_dir: Root of the local repository clone.

    Returns:
        owner/name of the GitHub repository behind the clone's origin remote,
        after git's insteadOf rewrites, inherited GIT_CONFIG_* ones included;
        inherited GIT_DIR and the other repository-location variables are
        dropped so repo_dir decides.

    Raises:
        LiveError: git cannot start, no origin remote, or it does not point
            at github.com; a URL git reads as a local path, such as
            github.com/o/r.git, does not.
    """
    proc = _start(
        ["git", "remote", "get-url", "origin"], repo_dir, _git_env(repo_dir), None
    )
    url = proc.stdout.strip()
    if proc.returncode != 0 or not url:
        raise LiveError(f"{repo_dir}: no origin remote")
    slug = _github_slug(url)
    if slug is None:
        raise LiveError(f"{repo_dir}: origin is not a GitHub repository")
    return slug


def _git_env(repo_dir: Path) -> dict[str, str]:
    listed = _start(["git", "rev-parse", "--local-env-vars"], repo_dir, None, None)
    local = set(listed.stdout.split())
    return {
        key: value
        for key, value in os.environ.items()
        if key not in local or key.startswith("GIT_CONFIG")
    }


def _github_slug(url: str) -> str | None:
    if "://" not in url and "/" in url.split(":", 1)[0]:
        return None
    _, owner, name = parse_repo_from_git_url(url)
    if not owner or not name or not leads_to_github(url):
        return None
    return f"{owner}/{name}"


def gh_get(path: str) -> Any:
    """
    Args:
        path: REST path below api.github.com, without a leading slash.

    Returns:
        The decoded JSON body, or None when GitHub answers 404.

    Raises:
        Unreadable: GitHub answers 403 because the token may not read it.
        LiveError: Any other failure of gh, a used-up rate limit included.
    """
    return _gh(path, [])


def gh_list(path: str, key: str | None) -> list[Any]:
    """
    Args:
        path: REST path of a list endpoint below api.github.com.
        key: Field holding the items when each page is an object, such as
            "secrets"; None when each page is a JSON array.

    Returns:
        Every item of every page.

    Raises:
        Unreadable: GitHub answers 403 because the token may not read it.
        LiveError: GitHub answers 404 or gh fails otherwise.
    """
    pages = _gh(path, ["--paginate", "--slurp"])
    if pages is None:
        raise LiveError(f"gh api {path} failed with HTTP 404")
    return [item for page in pages for item in (page[key] if key else page)]


def gh_write(method: str, path: str, body: Any) -> None:
    """
    Args:
        method: HTTP method of the write, such as PATCH.
        path: REST path below api.github.com, without a leading slash.
        body: JSON body handed to gh through stdin, or None for none.

    Raises:
        LiveError: gh cannot start or GitHub refuses the write.
    """
    args = [*GH_API, "--method", method, path]
    if body is not None:
        args += ["--input", "-"]
    proc = _start(args, None, None, None if body is None else json.dumps(body))
    if proc.returncode != 0:
        status = _STATUS.search(proc.stderr)
        reason = f"HTTP {status.group(1)}" if status else "no HTTP status"
        raise LiveError(f"gh api --method {method} {path} failed with {reason}")


def gh_secret_set(slug: str, environment: str | None, name: str, value: str) -> None:
    """
    Args:
        slug: owner/name of the GitHub repository.
        environment: Environment of the secret, or None for the repository.
        name: Secret name.
        value: Secret value; it reaches gh through stdin only.

    Raises:
        LiveError: gh cannot start or refuses the secret.
    """
    args = ["gh", "secret", "set", f"--repo={GITHUB_HOST}/{slug}"]
    if environment is not None:
        args.append(f"--env={environment}")
    proc = _start([*args, "--", name], None, None, value)
    if proc.returncode != 0:
        status = _STATUS.search(proc.stderr)
        reason = f"HTTP {status.group(1)}" if status else f"exit {proc.returncode}"
        raise LiveError(f"gh secret set {name} failed with {reason}")


def run_tool(args: list[str]) -> subprocess.CompletedProcess:
    """
    Args:
        args: argv of a local tool, run without a shell and with stdin
            closed; GPG_TTY names the calling terminal when it is unset, so
            a gpg pinentry can still ask for the passphrase.

    Returns:
        The finished process with its output captured as text.

    Raises:
        LiveError: The tool cannot start or its output is no UTF-8 text.
    """
    return _start(args, None, _tty_env(), None)


def _tty_env() -> dict[str, str] | None:
    if "GPG_TTY" in os.environ:
        return None
    for fd in (0, 2):
        if os.isatty(fd):
            return {**os.environ, "GPG_TTY": os.ttyname(fd)}
    return None


def _start(
    args: list[str],
    cwd: Path | None,
    env: dict[str, str] | None,
    stdin: str | None,
) -> subprocess.CompletedProcess:
    feed: dict[str, Any] = (
        {"stdin": subprocess.DEVNULL} if stdin is None else {"input": stdin}
    )
    try:
        return subprocess.run(
            args,
            cwd=cwd,
            env=env,
            capture_output=True,
            text=True,
            check=False,
            **feed,
        )
    except OSError as exc:
        raise LiveError(f"{args[0]} cannot start: {exc.strerror}") from exc
    except UnicodeDecodeError as exc:
        raise LiveError(f"{args[0]} did not answer with UTF-8 text") from exc


def _gh(path: str, extra: list[str]) -> Any:
    proc = _start([*GH_GET, path, *extra], None, None, None)
    if proc.returncode == 0:
        return json.loads(proc.stdout)
    match = _STATUS.search(proc.stderr)
    if match is None:
        raise LiveError(f"gh api {path} failed without an HTTP status")
    if match.group(1) == "404":
        return None
    if "rate limit" in proc.stderr.lower():
        raise LiveError(f"gh api {path}: GitHub's rate limit is used up, try later")
    if match.group(1) == "403":
        raise Unreadable(path)
    raise LiveError(f"gh api {path} failed with HTTP {match.group(1)}")
