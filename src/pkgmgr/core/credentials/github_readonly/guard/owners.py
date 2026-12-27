from __future__ import annotations

import re
import urllib.parse

from pkgmgr.core.git.urls import without_secrets

from ..gh import HOST
from .args import (
    OTHER_REPO_FLAGS,
    OWNER_FLAGS,
    REPO_FLAGS,
    REPO_LIST_FLAGS,
    SEARCH_FLAGS,
    Parsed,
    flag_values,
    parse,
    url_owners,
)

LOGIN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")
SCP_STYLE = re.compile(r"^(?:[^@/:]+@)?(?P<host>[^/:]+):(?P<path>.+)$")
API_BASE = r"^(?:https://api\.github\.com)?/?"
API_OWNER_PATH = re.compile(
    API_BASE + r"(?:repos|orgs|users)/(?P<owner>[^/?#]+)", re.IGNORECASE
)
API_GRAPHQL = re.compile(API_BASE + r"graphql(?:[?#].*)?$", re.IGNORECASE)
API_OWNER_FREE = re.compile(
    API_BASE + r"(?:user(?!/+[\d%])|rate_limit|meta)(?:[/?#].*)?$", re.IGNORECASE
)
QUERY = re.compile(r"[?#]")
SEARCH_OWNER = re.compile(
    r"\b(?:repo|user|org):[\"']?(?P<owner>[A-Za-z0-9][A-Za-z0-9_-]*)", re.IGNORECASE
)
OWNER_PLACEHOLDERS = ("{owner}", ":owner")
CROSS_OWNER_COMMANDS = ("search", "status")
COMMANDS = (
    "api",
    "at",
    "attestation",
    "browse",
    "cache",
    "discussion",
    "gpg-key",
    "help",
    "issue",
    "label",
    "org",
    "pr",
    "project",
    "release",
    "repo",
    "rs",
    "ruleset",
    "run",
    "secret",
    "ssh-key",
    "variable",
    "version",
    "workflow",
)
WITHOUT_COMMAND = ([], ["-h"], ["--help"], ["--version"])
REPO_WITHOUT_ARGUMENT = (
    "autolink",
    "deploy-key",
    "gitignore",
    "license",
    "read-dir",
    "read-file",
)
REPO_LIST = ("list", "ls")
REPO_CLONE = "clone"
REPO_SOURCES = ("-s", "-p", "--template")
OTHER_REPO_SUBCOMMANDS = {"issue": "transfer", "label": "clone"}
REPO_LIST_COMMANDS = ("secret", "variable")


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
        try:
            parts = urllib.parse.urlsplit(text)
        except ValueError:
            return ""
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


def _option_owners(parsed: Parsed, names: tuple[str, ...]) -> list[tuple[str, str]]:
    """
    Args:
        parsed: the parsed gh arguments.
        names: flags that take a repository.

    Returns:
        (owner, where) for each value they carry, the owner empty when the
        value names none.
    """
    return [
        (repo_arg_owner(o.value or ""), f"the gh option {o.name} {o.value}")
        for o in flag_values(parsed, names)
    ]


def _climbs(endpoint: str) -> bool:
    """
    Args:
        endpoint: a gh api path.

    Returns:
        Whether a part of it, decoded, is . or .., so that the server may
        read another path than the one written at its start.
    """
    path = urllib.parse.unquote(QUERY.split(endpoint)[0])
    return any(part in (".", "..") for part in path.split("/"))


def _api_owners(endpoints: list[str]) -> tuple[list[tuple[str, str]], str]:
    named = []
    for endpoint in endpoints:
        match = API_OWNER_PATH.match(endpoint)
        if API_GRAPHQL.match(endpoint):
            return named, "gh api graphql may read any owner, which cannot be proven"
        if _climbs(endpoint) or not (match or API_OWNER_FREE.match(endpoint)):
            return named, (
                f"cannot tell which owner the gh api path {without_secrets(endpoint)} "
                "reads: use a repos/OWNER/..., orgs/OWNER/... or users/OWNER/... path"
            )
        if match and match.group("owner") not in OWNER_PLACEHOLDERS:
            named.append((match.group("owner"), f"the api path {endpoint}"))
    return named, ""


def _repo_arguments(parsed: Parsed) -> list[tuple[str, str]]:
    """
    Args:
        parsed: the parsed arguments of a gh repo command.

    Returns:
        (owner, where) for each argument of the subcommand that may be a
        repository or, for its list, an owner; the owner empty when it names
        none.
    """
    words = parsed.positionals[1:]
    if not words or words[0] in REPO_WITHOUT_ARGUMENT:
        return []
    subcommand, *rest = words
    if subcommand in REPO_LIST:
        return [(arg, f"the owner argument {arg}") for arg in rest]
    if subcommand == REPO_CLONE and parsed.exact:
        rest = rest[:1]
    return [(repo_arg_owner(arg), f"the repository argument {arg}") for arg in rest]


def _repo_owners(parsed: Parsed) -> tuple[list[tuple[str, str]], str]:
    named = _repo_arguments(parsed)
    if named and not named[0][0]:
        return named, (
            f"{named[0][1]} names no owner (a bare name means the authenticated "
            "user's): give OWNER/REPO"
        )
    later = named[1:] + _option_owners(parsed, REPO_SOURCES)
    return named[:1] + [item for item in later if LOGIN.match(item[0])], ""


def _beside_repository(parsed: Parsed) -> list[str]:
    """
    Args:
        parsed: the parsed gh arguments.

    Returns:
        The arguments that may name a repository beside the one gh works on: the
        source of `gh label clone`, the target of `gh issue transfer` and the
        lists of `gh secret` and `gh variable`.
    """
    if not parsed.positionals:
        return []
    command, *words = parsed.positionals
    if OTHER_REPO_SUBCOMMANDS.get(command) in words:
        return words
    if command not in REPO_LIST_COMMANDS:
        return []
    lists = [option.value or "" for option in flag_values(parsed, REPO_LIST_FLAGS)]
    return ",".join(lists).split(",")


def _other_repositories(parsed: Parsed) -> list[tuple[str, str]]:
    """
    Args:
        parsed: the parsed gh arguments.

    Returns:
        (owner, where) for each repository of _beside_repository.
    """
    values = _beside_repository(parsed)
    owners = ((repo_arg_owner(value.strip()), value) for value in values)
    return [
        (owner, f"the repository argument {value}")
        for owner, value in owners
        if LOGIN.match(owner)
    ]


def _leading_flag(gh_args: list[str]) -> str:
    """
    Args:
        gh_args: the arguments handed to gh, its command first.

    Returns:
        The flag in front of the gh command, or of the subcommand of gh repo,
        empty without one; a lone help or version flag is none.
    """
    words = gh_args[1:] if gh_args[:1] == ["repo"] else gh_args
    if words in WITHOUT_COMMAND or not words[0].startswith("-"):
        return ""
    return words[0]


def _refusal(gh_args: list[str]) -> str:
    """
    Args:
        gh_args: the arguments handed to gh, its command first.

    Returns:
        Why the command must not run, whatever owner it names; empty when it
        may.
    """
    flag = _leading_flag(gh_args)
    if flag:
        return (
            f"{flag} stands in front of the gh command or subcommand, so the owner "
            "it reads cannot be checked: put the gh command first, its flags last"
        )
    if gh_args in WITHOUT_COMMAND or gh_args[0] in COMMANDS:
        return ""
    command = gh_args[0]
    if command in CROSS_OWNER_COMMANDS:
        return f"gh {command} reads across owners, so no owner token fits it"
    return (
        f"pkgmgr cannot tell which owner gh {without_secrets(command)} reads, or "
        "whether it shows or changes the stored token or starts another program. Only these commands "
        f"run: {', '.join(COMMANDS)}"
    )


def _command_owners(
    parsed: Parsed, gh_args: list[str]
) -> tuple[list[tuple[str, str]], str]:
    refusal = _refusal(gh_args)
    if refusal or not gh_args:
        return [], refusal
    if gh_args[0] == "api":
        return _api_owners(parsed.positionals[1:])
    if gh_args[0] == "repo":
        return _repo_owners(parsed)
    return _other_repositories(parsed), ""


def named_owners(gh_args: list[str]) -> tuple[list[tuple[str, str]], str]:
    """
    Args:
        gh_args: the arguments handed to gh, its command first.

    Returns:
        (owner, where) for each owner the arguments name: every flag that
        takes a repository or an owner, any github.com URL in any argument,
        the repos/OWNER, orgs/OWNER and users/OWNER paths of `gh api`, and
        the positional arguments and REPO_SOURCES of `gh repo SUBCOMMAND`
        (past the first argument only those whose OWNER part may be a
        login), the repositories of _other_repositories and the repo:, user:
        and org: of a search, under every reading of flags of unknown arity;
        and why the arguments must not run at all (empty when they may): a gh command
        outside COMMANDS, a flag in front of the gh command or of the `gh
        repo` subcommand (a lone help or version flag may run), `gh api
        graphql`, a `gh api` path naming no owner, or a `gh repo` repository
        argument without an owner.
    """
    parsed = parse(gh_args)
    api = gh_args[:1] == ["api"]
    named = _option_owners(parsed, (*REPO_FLAGS, *OTHER_REPO_FLAGS))
    named += [
        (o.value or "", f"the gh option {o.name} {o.value}")
        for o in flag_values(parsed, OWNER_FLAGS)
    ]
    named += [
        (owner, f"the github.com URL in {arg}")
        for arg in gh_args
        for owner in url_owners(arg, api)
    ]
    named += [
        (match["owner"], f"the search {o.value}")
        for o in flag_values(parsed, SEARCH_FLAGS)
        for match in SEARCH_OWNER.finditer(o.value or "")
    ]
    found, refusal = _command_owners(parsed, gh_args)
    return named + found, refusal
