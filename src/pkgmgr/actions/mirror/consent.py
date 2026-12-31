from __future__ import annotations

import sys
from dataclasses import replace

from pkgmgr.core.git.queries import get_config_values
from pkgmgr.core.git.urls import (
    api_repository,
    looks_like_git_remote,
    redact_urls,
    shown_in_full,
)
from pkgmgr.core.prompt import confirmed
from pkgmgr.core.text import visible

from .git_remote import build_default_ssh_url
from .types import (
    MirrorMap,
    RepoMirrorContext,
    Repository,
    UnclearAddressError,
    git_mirrors_only,
)


def _replaced(ctx: RepoMirrorContext, name: str) -> str:
    """
    Returns:
        The git address of the config that the MIRRORS file takes the name from,
        "" when there is none.
    """
    declared = ctx.config_mirrors.get(name, "")
    lost = looks_like_git_remote(declared) and declared != ctx.file_mirrors[name]
    return declared if lost else ""


def is_declared(ctx: RepoMirrorContext, name: str) -> bool:
    """
    Args:
        ctx: the mirrors of a repository.
        name: a mirror of its MIRRORS file.

    Returns:
        Whether the config has the address of that mirror, under whatever name, and
        loses no other git address when the file gives this name to it.
    """
    known = ctx.file_mirrors[name] in ctx.config_mirrors.values()
    return known and not _replaced(ctx, name)


def _only_in_file(repo: Repository, ctx: RepoMirrorContext) -> MirrorMap:
    """
    Returns:
        The git mirrors of the MIRRORS file that the user did not choose. An
        address of the config, of the repository itself or of `origin` is
        chosen, unless it takes the name of another mirror of the config, which
        would drop out unseen. That is chosen once `origin` pushes to the new
        address and no longer to the old one. If the config or the repository
        itself has the new address too, `origin` proves no choice, so the
        question comes back until the config itself is changed.
    """
    listed = git_mirrors_only(ctx.used_file_mirrors)
    if not listed:
        return {}
    own = {build_default_ssh_url(repo), *ctx.config_mirrors.values()}
    pushed = {*get_config_values("remote.origin.pushurl", cwd=ctx.repo_dir)}
    fetched = {*get_config_values("remote.origin.url", cwd=ctx.repo_dir)}

    def chosen(name: str, url: str) -> bool:
        declared = _replaced(ctx, name)
        if declared:
            return url in pushed - own and declared not in pushed
        return url in own | pushed | fetched

    return {name: url for name, url in listed.items() if not chosen(name, url)}


def refuse_unclear(mirrors: MirrorMap) -> None:
    """
    Raises:
        UnclearAddressError: A question could not show where one of them leads.
    """
    for name, url in mirrors.items():
        if not shown_in_full(url):
            raise UnclearAddressError(
                f"mirror {visible(name)}: {visible(redact_urls(url))} does not show "
                "where it leads, so nothing was done with it. Only the MIRRORS file "
                "names it, and everybody who can change the repository can change "
                "that file. Use the plain form 'https://HOST/OWNER/NAME.git' there."
            )


def agreed(
    repo: Repository, ctx: RepoMirrorContext, question: str, preview: bool
) -> RepoMirrorContext:
    """
    Ask before a mirror is used that only the MIRRORS file names. That file is
    part of the repository, so everybody who can change the repository can
    change it.

    Args:
        repo: the repository's config entry.
        ctx: its mirrors.
        question: what would be done with these mirrors.
        preview: only say what would be asked, and go on as after a yes.

    Returns:
        ctx, or after a no a copy whose MIRRORS file lacks these mirrors.

    Raises:
        UnclearAddressError: The question could not show where one of them leads.
    """
    unknown = _only_in_file(repo, ctx)
    if not unknown:
        return ctx
    refuse_unclear(unknown)
    print(f"Only the MIRRORS file of {ctx.identifier} names these mirrors:")
    for name, url in unknown.items():
        declared = redact_urls(_replaced(ctx, name))
        instead = f" instead of {declared} from your config" if declared else ""
        repository = "/".join(api_repository(url) or ())
        place = f" (repository {repository})" if repository else ""
        print(f"  {name}: {redact_urls(url)}{place}{instead}")
    print(
        "Everybody who can change the repository can change that file. To take them "
        f"into your own config, run 'pkgmgr mirror merge file config {ctx.identifier}'."
    )
    if preview:
        print(f"[PREVIEW] Would ask: {question}")
        return ctx
    if confirmed(question):
        return ctx
    print(f"[ERROR] Not used without a yes: {', '.join(unknown)}", file=sys.stderr)
    kept = {n: url for n, url in ctx.file_mirrors.items() if n not in unknown}
    return replace(ctx, file_mirrors=kept)
