from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any

from pkgmgr.actions.mirror.url_utils import parse_repo_from_git_url

GITHUB_HOST = "github.com"
GH_GET = ("gh", "api", "--hostname", GITHUB_HOST, "--method", "GET")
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
    proc = _start(["git", "remote", "get-url", "origin"], repo_dir, _git_env(repo_dir))
    url = proc.stdout.strip()
    if proc.returncode != 0 or not url:
        raise LiveError(f"{repo_dir}: no origin remote")
    slug = _github_slug(url)
    if slug is None:
        raise LiveError(f"{repo_dir}: origin is not a GitHub repository")
    return slug


def _git_env(repo_dir: Path) -> dict[str, str]:
    listed = _start(["git", "rev-parse", "--local-env-vars"], repo_dir, None)
    local = set(listed.stdout.split())
    return {
        key: value
        for key, value in os.environ.items()
        if key not in local or key.startswith("GIT_CONFIG")
    }


def _github_slug(url: str) -> str | None:
    if "://" not in url and "/" in url.split(":", 1)[0]:
        return None
    host, owner, name = parse_repo_from_git_url(url)
    if host.lower() != GITHUB_HOST or not owner or not name:
        return None
    return f"{owner}/{name}"


def gh_get(path: str) -> Any:
    """
    Args:
        path: REST path below api.github.com, without a leading slash.

    Returns:
        The decoded JSON body, or None when GitHub answers 404.

    Raises:
        Unreadable: GitHub answers 403.
        LiveError: Any other failure of gh.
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
        Unreadable: GitHub answers 403.
        LiveError: GitHub answers 404 or gh fails otherwise.
    """
    pages = _gh(path, ["--paginate", "--slurp"])
    if pages is None:
        raise LiveError(f"gh api {path} failed with HTTP 404")
    return [item for page in pages for item in (page[key] if key else page)]


def _start(
    args: list[str], cwd: Path | None, env: dict[str, str] | None
) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(
            args,
            cwd=cwd,
            env=env,
            capture_output=True,
            text=True,
            check=False,
            stdin=subprocess.DEVNULL,
        )
    except OSError as exc:
        raise LiveError(f"{args[0]} cannot start: {exc.strerror}") from exc


def _gh(path: str, extra: list[str]) -> Any:
    proc = _start([*GH_GET, path, *extra], None, None)
    if proc.returncode == 0:
        return json.loads(proc.stdout)
    match = _STATUS.search(proc.stderr)
    if match is None:
        raise LiveError(f"gh api {path} failed without an HTTP status")
    if match.group(1) == "404":
        return None
    if match.group(1) == "403":
        raise Unreadable(path)
    raise LiveError(f"gh api {path} failed with HTTP {match.group(1)}")
