from __future__ import annotations

import re
import urllib.parse

from ..gh import HOST
from ..paths import OWNER
from .args import OWNER_FLAGS, REPO_FLAGS, Parsed, flag_values, parse, url_owners

SCP_STYLE = re.compile(r"^(?:[^@/:]+@)?(?P<host>[^/:]+):(?P<path>[^/].*)$")
API_BASE = r"^(?:https://api\.github\.com)?/?"
API_OWNER_PATH = re.compile(
    API_BASE + r"(?:repos|orgs|users)/(?P<owner>[^/?#]+)", re.IGNORECASE
)
API_GRAPHQL = re.compile(API_BASE + r"graphql(?:[?#].*)?$", re.IGNORECASE)
API_OWNER_FREE = re.compile(
    API_BASE + r"(?:user|rate_limit|meta)(?:[/?#].*)?$", re.IGNORECASE
)
OWNER_PLACEHOLDERS = ("{owner}", ":owner")
CROSS_OWNER_COMMANDS = ("search", "status")
LONE_FLAGS = (["--help"], ["--version"])
REPO_SUBGROUPS = ("autolink", "deploy-key", "gitignore", "license")
REPO_LIST = "list"


def github_host(host: str) -> bool:
    """
    Args:
        host: a host name.

    Returns:
        Whether gh takes it for github.com: github.com itself or any host
        below it, such as www.github.com or ssh.github.com.
    """
    host = host.lower()
    return host == HOST or host.endswith(f".{HOST}")


def _path_owner(path: str) -> str:
    parts = [part for part in path.split("/") if part]
    return parts[0] if len(parts) >= 2 else ""


def url_owner(url: str) -> str:
    """
    Args:
        url: a git remote URL, https, ssh:// or scp-like.

    Returns:
        The owner of a github.com repository URL, empty for any other URL.
    """
    text = url.strip()
    if "://" in text:
        parts = urllib.parse.urlsplit(text)
        return _path_owner(parts.path) if github_host(parts.hostname or "") else ""
    match = SCP_STYLE.match(text)
    if match and github_host(match.group("host")):
        return _path_owner(match.group("path"))
    return ""


def repo_arg_owner(value: str) -> str:
    """
    Args:
        value: a gh repository argument: OWNER/REPO, HOST/OWNER/REPO or a URL.

    Returns:
        The owner of a github.com repository, empty for anything else.
    """
    if "://" in value or "@" in value:
        return url_owner(value)
    parts = value.split("/")
    if len(parts) == 2:
        return parts[0]
    if len(parts) == 3 and github_host(parts[0]):
        return parts[1]
    return ""


def _api_owners(endpoints: list[str]) -> tuple[list[tuple[str, str]], str]:
    named = []
    for endpoint in endpoints:
        match = API_OWNER_PATH.match(endpoint)
        if match:
            owner = match.group("owner")
            if owner not in OWNER_PLACEHOLDERS:
                named.append((owner, f"the api path {endpoint}"))
        elif API_GRAPHQL.match(endpoint):
            return named, "gh api graphql may read any owner, which cannot be proven"
        elif not API_OWNER_FREE.match(endpoint):
            return named, (
                f"cannot tell which owner the gh api path {endpoint} reads: use a "
                "repos/OWNER/..., orgs/OWNER/... or users/OWNER/... path"
            )
    return named, ""


def _repo_owners(args: list[str]) -> tuple[list[tuple[str, str]], str]:
    subcommand, rest = (args[0], args[1:]) if args else ("", [])
    if subcommand in REPO_SUBGROUPS:
        return [], ""
    if subcommand == REPO_LIST:
        return [(arg, f"the owner argument {arg}") for arg in rest], ""
    named = [(repo_arg_owner(arg), f"the repository argument {arg}") for arg in rest]
    if rest and not named[0][0]:
        return named, (
            f"the repository argument {rest[0]} names no owner (a bare name means "
            "the authenticated user's): give OWNER/REPO"
        )
    later = [(owner, where) for owner, where in named[1:] if OWNER.match(owner)]
    return named[:1] + later, ""


def _command_owners(
    parsed: Parsed, gh_args: list[str]
) -> tuple[list[tuple[str, str]], str]:
    command = gh_args[0] if gh_args else ""
    words = parsed.positionals[1:]
    if command.startswith("-") and gh_args not in LONE_FLAGS:
        return [], (
            f"{command} stands in front of the gh command, so the owner it reads "
            "cannot be checked: put the gh command first"
        )
    if command in CROSS_OWNER_COMMANDS:
        return [], f"gh {command} reads across owners, so no owner token fits it"
    if command == "api":
        return _api_owners(words)
    if command == "repo":
        return _repo_owners(words)
    return [], ""


def named_owners(gh_args: list[str]) -> tuple[list[tuple[str, str]], str]:
    """
    Args:
        gh_args: the arguments handed to gh, its command first.

    Returns:
        (owner, where) for each owner the arguments name: -R/--repo,
        -o/--org/--owner, any github.com URL in any argument, the
        repos/OWNER, orgs/OWNER and users/OWNER paths of `gh api`, and the
        positional arguments of `gh repo SUBCOMMAND` (past the first one
        only those whose OWNER part is a valid login), under every reading
        of flags of unknown arity; and why the arguments must not run at
        all (empty when they may): a flag in front of the gh command (a
        lone --help or --version may run), `gh search`, `gh status`, `gh
        api graphql`, a `gh api` path naming no owner, or a `gh repo`
        repository argument without an owner.
    """
    parsed = parse(gh_args)
    named = [
        (repo_arg_owner(o.value or ""), f"the gh option {o.name} {o.value}")
        for o in flag_values(parsed, REPO_FLAGS)
    ]
    named += [
        (o.value or "", f"the gh option {o.name} {o.value}")
        for o in flag_values(parsed, OWNER_FLAGS)
    ]
    named += [
        (owner, f"the github.com URL in {arg}")
        for arg in gh_args
        for owner in url_owners(arg)
    ]
    found, refusal = _command_owners(parsed, gh_args)
    return named + found, refusal
