from __future__ import annotations

import os
import re
import sys

from pkgmgr.core.git.errors import GitBaseError
from pkgmgr.core.git.run import run as git_run

from ..checks import COMMAND
from ..gh import passthrough
from ..paths import owner_dir, owner_login, stored_token
from .args import flag_repo
from .owners import named_owners, repo_arg_owner, url_owner

GH_REPO = "GH_REPO"
ORIGIN = "origin"
REMOTE = re.compile(r"^(?P<name>[^\t]+)\t(?P<url>.*) \((?:fetch|push)\)(?: \[.*\])?$")
GH_RESOLVED = r"^remote\..*\.gh-resolved$"
GIVE_REPO = "give --repo OWNER/REPO"


def _git(*args: str) -> str:
    """
    Returns:
        The stdout of git with args in the current directory, read in scan
        mode, empty when git fails.
    """
    try:
        return git_run(list(args), scan=True)
    except GitBaseError:
        return ""


def github_remotes() -> dict[str, str]:
    """
    Returns:
        The current directory's remotes whose fetch URL, or else push URL, as
        git resolves it, is a github.com repository, mapped to its owner.
    """
    found: dict[str, str] = {}
    for line in _git("remote", "-v").splitlines():
        remote = REMOTE.match(line)
        owner = url_owner(remote["url"]) if remote else ""
        if remote and owner:
            found.setdefault(remote["name"], owner)
    return found


def gh_defaults() -> list[str]:
    """
    Returns:
        The values of the current clone's gh default repository settings
        (remote.NAME.gh-resolved, written by `gh repo set-default`): "base"
        or an OWNER/REPO.
    """
    lines = _git("config", "--get-regexp", GH_RESOLVED).splitlines()
    return [line.partition(" ")[2].strip() for line in lines if line.strip()]


def gh_default_set() -> bool:
    """
    Returns:
        Whether the current clone holds a gh default repository.
    """
    return bool(gh_defaults())


def base_owners(gh_args: list[str]) -> list[tuple[str, str]]:
    """
    Args:
        gh_args: the arguments handed to gh.

    Returns:
        (owner, where) for each repository gh may take from the current
        clone as its base repository: every github.com remote and every gh
        default naming OWNER/REPO; none when -R/--repo or GH_REPO, which `gh
        repo` does not read, names the repository instead.
    """
    if flag_repo(gh_args) or (env_owners() and gh_args[:1] != ["repo"]):
        return []
    found = [
        (owner, f"the github.com remote {name} of the current directory")
        for name, owner in sorted(github_remotes().items())
    ]
    found += [
        (repo_arg_owner(value), f"the gh default repository {value}")
        for value in gh_defaults()
        if "/" in value
    ]
    return found


def remote_owner() -> tuple[str, str, str]:
    """
    Returns:
        The owner of the origin remote (empty when it does not apply),
        where it came from, and why gh might resolve another base
        repository (empty when it cannot).
    """
    source = "the origin remote of the current directory"
    if gh_default_set():
        return (
            "",
            source,
            (
                "this clone has a gh default repository (gh repo set-default), "
                f"which gh prefers to origin: {GIVE_REPO}"
            ),
        )
    remotes = github_remotes()
    if len(remotes) > 1 or (remotes and ORIGIN not in remotes):
        return (
            "",
            source,
            (
                f"this clone has the github.com remotes {', '.join(sorted(remotes))}, "
                f"so gh may pick another base repository than origin: {GIVE_REPO}"
            ),
        )
    return remotes.get(ORIGIN, ""), source, ""


def resolve_owner(repo: str, gh_args: list[str]) -> tuple[str, str, str]:
    """
    Args:
        repo: the --repo given to pkgmgr, empty for none.
        gh_args: the arguments handed to gh.

    Returns:
        The owner as found (empty when none), where it came from, and why
        no owner may be picked (empty when one may).
    """
    if repo:
        return repo_arg_owner(repo), f"--repo {repo}", ""
    flagged = flag_repo(gh_args)
    if flagged:
        return repo_arg_owner(flagged), f"the gh option -R/--repo {flagged}", ""
    for owner, where in env_owners():
        return owner, where, ""
    return remote_owner()


def env_owners() -> list[tuple[str, str]]:
    """
    Returns:
        (owner, where) for the repository GH_REPO names, [] without it.
    """
    env_repo = os.environ.get(GH_REPO, "")
    return [(repo_arg_owner(env_repo), f"{GH_REPO}={env_repo}")] if env_repo else []


def _fail(text: str) -> int:
    print(f"{COMMAND} gh: error: {text}", file=sys.stderr)
    return 1


def _objection(owner: str, source: str, named: list[tuple[str, str]]) -> str:
    """
    Args:
        owner: the login whose token gh would get.
        source: where it came from.
        named: (owner, where) for all that gh may read.

    Returns:
        Why one of them does not fit the token, empty when all do.
    """
    for other, where in named:
        if not other:
            return f"{where} names no owner: give OWNER/REPO"
        if other.lower() != owner:
            return (
                f"{where} names another owner than {owner} (from {source}): "
                "run it with --repo of that owner"
            )
    return ""


def run_gh(repo: str, gh_args: list[str]) -> int:
    """
    Args:
        repo: the --repo given to pkgmgr, empty for none.
        gh_args: the arguments handed to gh.

    Returns:
        gh's exit code, 1 when no stored owner token applies, gh_args may
        read across owners, or gh_args, GH_REPO or the current clone's
        remotes name another owner; gh then never runs and no other token
        stands in.
    """
    named, refusal = named_owners(gh_args)
    found, source, problem = resolve_owner(repo, gh_args)
    if refusal or problem:
        return _fail(refusal or problem)
    if not found:
        return _fail(
            f"no github.com owner in {source}: pass --repo OWNER/REPO or run it "
            "inside a clone of a github.com repository"
        )
    try:
        owner = owner_login(found)
    except ValueError as error:
        return _fail(f"{source}: {error}")
    named += env_owners() + base_owners(gh_args)
    objection = _objection(owner, source, named)
    if objection:
        return _fail(objection)
    config_dir = owner_dir(owner)
    if not stored_token(config_dir):
        return _fail(
            f"no read-only token stored for {owner} (from {source}): run "
            f"{COMMAND} setup --owner {owner}"
        )
    return passthrough(config_dir, gh_args)
