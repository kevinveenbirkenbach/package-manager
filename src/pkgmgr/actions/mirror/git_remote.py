from __future__ import annotations

from pkgmgr.core.git.commands import (
    add_remote,
    add_remote_push_url,
    set_remote_url,
)
from pkgmgr.core.git.queries import get_config_values, list_remotes
from pkgmgr.core.git.urls import redact_urls

from .types import MirrorMap, RepoMirrorContext, Repository, git_mirrors_only


def build_default_ssh_url(repo: Repository) -> str | None:
    provider = repo.get("provider")
    account = repo.get("account")
    name = repo.get("repository")
    port = repo.get("port")

    if not provider or not account or not name:
        return None

    if port:
        return f"ssh://git@{provider}:{port}/{account}/{name}.git"

    return f"git@{provider}:{account}/{name}.git"


def determine_primary_remote_url(
    repo: Repository,
    ctx: RepoMirrorContext,
) -> str | None:
    """
    Priority order (GIT URLS ONLY):
      1. origin from resolved mirrors (if it is a git URL)
      2. first git URL from MIRRORS file (in file order)
      3. first git URL from config mirrors (in config order)
      4. default SSH URL
    """
    resolved = git_mirrors_only(ctx.resolved_mirrors)
    if "origin" in resolved:
        return resolved["origin"]
    for mirrors in (ctx.file_mirrors, ctx.config_mirrors):
        for url in git_mirrors_only(mirrors).values():
            return url
    return build_default_ssh_url(repo)


def git_targets(repo: Repository, ctx: RepoMirrorContext) -> MirrorMap:
    """
    Args:
        repo: the repository's config entry.
        ctx: its mirrors.

    Returns:
        Its git mirrors, or the repository itself as `origin` when none is
        declared.
    """
    primary = determine_primary_remote_url(repo, ctx)
    return git_mirrors_only(ctx.resolved_mirrors) or (
        {"origin": primary} if primary else {}
    )


def _show_change(kind: str, before: list[str], after: list[str]) -> None:
    for url in before:
        if url not in after:
            print(f"  - {kind} {redact_urls(url)}")
    for url in after:
        print(f"  {' ' if url in before else '+'} {kind} {redact_urls(url)}")


def ensure_origin_remote(
    repo: Repository,
    ctx: RepoMirrorContext,
    preview: bool,
) -> None:
    """
    Make `origin` fetch from the primary URL and push to it and to every other
    git mirror, and to nothing else.

    Args:
        repo: the repository's config entry.
        ctx: its mirrors, whose directory is a git checkout.
        preview: print the git commands instead of running them.

    Raises:
        GitBaseError: A git command failed. The primary URL replaces all others
            before these are added again, so no push goes to a removed mirror.
    """
    primary = determine_primary_remote_url(repo, ctx)
    if not primary:
        print("[INFO] No git address is known for it. Nothing to do.")
        return
    mirrors = git_mirrors_only(ctx.resolved_mirrors).values()
    pushes = list(dict.fromkeys([primary, *mirrors]))

    cwd = ctx.repo_dir
    fetched = get_config_values("remote.origin.url", cwd=cwd)
    pushed = get_config_values("remote.origin.pushurl", cwd=cwd)
    if fetched == [primary] and sorted(pushed) == sorted(pushes):
        print("[OK] 'origin' already has these addresses:")
        _show_change("fetch", fetched, [primary])
        _show_change("push ", pushed, pushes)
        return

    print("'origin' changes:")
    _show_change("fetch", fetched, [primary])
    _show_change("push ", pushed, pushes)
    if "origin" not in list_remotes(cwd=cwd):
        add_remote("origin", primary, cwd=cwd, preview=preview)
    set_remote_url("origin", primary, cwd=cwd, push=False, preview=preview)
    set_remote_url("origin", primary, cwd=cwd, push=True, preview=preview)
    for url in pushes[1:]:
        add_remote_push_url("origin", url, cwd=cwd, preview=preview)
