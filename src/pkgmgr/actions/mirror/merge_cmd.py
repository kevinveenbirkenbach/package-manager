from __future__ import annotations

import os
from typing import Any

from pkgmgr.core.config.load import _spelled_key, load_user_config
from pkgmgr.core.config.save import save_user_config
from pkgmgr.core.git.urls import redact_urls

from .consent import is_declared, refuse_unclear
from .context import for_each, is_checkout
from .io import write_mirrors_file
from .printing import print_header, print_named_mirrors
from .types import MirrorMap, RepoMirrorContext, Repository, git_mirrors_only

REPO_KEYS = ("provider", "account", "repository")


def _identity(repo: Repository) -> tuple[str, ...]:
    """
    Returns:
        What tells the entry from others: provider, account and repository, or
        the directory of an entry that has none of them.
    """
    key = _spelled_key(repo)
    return key if any(key) else (str(repo.get("directory", "")),)


def _set_in_config(
    config: dict[str, Any], repo: Repository, mirrors: MirrorMap
) -> None:
    """
    Args:
        config: the user config; it gets an entry for the repository if it has
            none.
        repo: the repository's config entry.
        mirrors: the mirrors of that entry from now on.
    """
    entries = config.setdefault("repositories", [])
    wanted = _identity(repo)
    entry = next(
        (
            entry
            for entry in entries
            if isinstance(entry, dict) and _identity(entry) == wanted
        ),
        None,
    )
    if entry is None:
        names = REPO_KEYS if any(_spelled_key(repo)) else ("directory",)
        entry = {name: repo[name] for name in names if name in repo}
        entries.append(entry)
    entry["mirrors"] = mirrors


def _merged(ctx: RepoMirrorContext, source: str) -> MirrorMap:
    """
    Args:
        ctx: the mirrors of a repository.
        source: "config" or "file", whichever wins on the same name.

    Returns:
        The mirrors of both; a line of the MIRRORS file that would take away a
        git mirror of the config is left out and named.

    Raises:
        UnclearAddressError: The config would get a git address from the file
            that it does not have yet and that does not show where it leads.
    """
    if source == "config":
        return {**ctx.file_mirrors, **ctx.config_mirrors}
    merged = ctx.resolved_mirrors
    for name, url in ctx.file_mirrors.items():
        if merged[name] != url:
            print(
                f"[WARN] {name} stays {redact_urls(merged[name])}: the MIRRORS file "
                f"gives that name to {redact_urls(url)}, which is no git address."
            )
    listed = ctx.used_file_mirrors.items()
    new = {name: url for name, url in listed if not is_declared(ctx, name)}
    refuse_unclear(git_mirrors_only(new))
    return merged


def merge_mirrors(
    selected_repos: list[Repository],
    repositories_base_dir: str,
    all_repos: list[Repository],
    source: str,
    target: str,
    preview: bool = False,
    user_config_path: str | None = None,
) -> bool:
    """
    Merge mirrors between config and MIRRORS file; the source wins on the same
    name, except that a line of the file never takes away a git mirror of the
    config. A target that already has every mirror is not written, and a
    repository that is not cloned gets no file.

    Args:
        selected_repos: the repositories.
        repositories_base_dir: base directory of repositories without a
            `directory` setting.
        all_repos: every configured repository.
        source: "config" or "file".
        target: the other one.
        preview: print what would be written.
        user_config_path: the user config, needed when target is "config".

    Returns:
        Whether every repository was merged.
    """
    path = os.path.expanduser(user_config_path or "")
    writes = target == "config" and bool(path) and not preview
    config = load_user_config(path) if writes else {}
    changed = False

    def merge(repo: Repository, ctx: RepoMirrorContext) -> bool:
        nonlocal changed
        print_header("[MIRROR MERGE]", ctx)
        if target == "file" and not is_checkout(ctx):
            print(f"[SKIP] There is no git checkout at {ctx.repo_dir} yet.")
            return True
        merged = _merged(ctx, source)
        present = ctx.config_mirrors if target == "config" else ctx.file_mirrors
        if merged == present:
            print(f"[OK] The {target} needs nothing from the {source}.")
            return True
        if target == "file":
            write_mirrors_file(ctx.repo_dir, merged, preview=preview)
            return True
        if writes:
            _set_in_config(config, repo, merged)
            changed = True
        print_named_mirrors("config mirrors after the merge", merged)
        return True

    done = for_each(selected_repos, repositories_base_dir, all_repos, merge)
    if changed:
        save_user_config(config, path)
        print(f"[OK] Saved updated config: {path}")
    elif target == "config" and not writes:
        print("[PREVIEW] The config was not changed.")
    return done
