from __future__ import annotations

import os

from pkgmgr.core.git.queries import probe_remote_reachable_detail
from pkgmgr.core.git.urls import redact_urls
from pkgmgr.core.text import visible

from .consent import agreed
from .context import for_each, is_checkout
from .git_remote import ensure_origin_remote, git_targets
from .printing import described, print_header
from .remote_provision import provision, set_visibility
from .types import MirrorMap, RepoMirrorContext, Repository

REASON_LENGTH = 240


def _reachable(name: str, url: str, repo_dir: str) -> bool:
    """
    Returns:
        Whether the remote answers; the outcome is printed with its reason.
    """
    cwd = repo_dir if os.path.isdir(repo_dir) else "."
    reachable, reason = probe_remote_reachable_detail(url, cwd=cwd)
    print(f"[{'OK' if reachable else 'WARN'}] {name}: {redact_urls(url)}")
    if not reachable and reason:
        text = visible(redact_urls(reason.strip()))
        if len(text) > REASON_LENGTH:
            text = text[:REASON_LENGTH].rstrip() + "…"
        print(f"       reason: {text}")
    return reachable


def _setup_local(repo: Repository, ctx: RepoMirrorContext, preview: bool) -> bool:
    print_header("[MIRROR SETUP:LOCAL]", ctx)
    if not is_checkout(ctx):
        print(f"[SKIP] There is no git checkout at {ctx.repo_dir} yet.")
        return True
    question = "Let 'origin' fetch from and push to them?"
    if agreed(repo, ctx, question, preview) is not ctx:
        print("'origin' stays as it is.")
        return False
    ensure_origin_remote(repo, ctx, preview)
    return True


def _all_reachable(targets: MirrorMap, repo_dir: str, preview: bool) -> bool:
    """
    Returns:
        Whether every target answers; a preview asks none and says so.
    """
    if preview:
        for name, url in targets.items():
            print(f"[PREVIEW] Would check whether {described(name, url)} answers.")
        return True
    answers = [_reachable(name, url, repo_dir) for name, url in targets.items()]
    return all(answers)


def _question(ensure_remote: bool, visibility: str | None) -> str:
    if not ensure_remote:
        return "Connect to them?"
    wanted = f" and make them {visibility}" if visibility else ""
    return f"Create missing repositories there{wanted}?"


def _provision_all(
    repo: Repository, targets: MirrorMap, visibility: str | None, preview: bool
) -> bool:
    """
    Args:
        repo: the repository's config entry.
        targets: the remote repositories to create if missing.
        visibility: "private" or "public" to enforce it, None to leave existing
            ones alone and to make new ones public only when the entry says
            `private: false`.
        preview: change nothing.

    Returns:
        Whether all of them exist, with the enforced visibility.
    """
    declared = "public" if repo.get("private") is False else "private"
    request = {
        "private": (visibility or declared) == "private",
        "description": str(repo.get("description") or ""),
        "preview": preview,
    }
    done = True
    for name, url in targets.items():
        print(f"[REMOTE ENSURE] ensuring {described(name, url)}")
        done &= provision(url=url, **request) and (
            visibility is None or set_visibility(url=url, **request)
        )
    return done


def _setup_remote(
    repo: Repository,
    ctx: RepoMirrorContext,
    preview: bool,
    ensure_remote: bool,
    visibility: str | None,
) -> bool:
    print_header("[MIRROR SETUP:REMOTE]", ctx)
    allowed = agreed(repo, ctx, _question(ensure_remote, visibility), preview)
    done = allowed is ctx
    targets = git_targets(repo, allowed)
    if not targets:
        print("[INFO] No git mirrors to probe or provision.")
    if ensure_remote:
        done &= _provision_all(repo, targets, visibility, preview)
    return _all_reachable(targets, ctx.repo_dir, preview) and done


def setup_mirrors(
    selected_repos: list[Repository],
    repositories_base_dir: str,
    all_repos: list[Repository],
    preview: bool = False,
    local: bool = True,
    remote: bool = True,
    ensure_remote: bool = False,
    ensure_visibility: str | None = None,
) -> bool:
    """
    Args:
        selected_repos: the repositories.
        repositories_base_dir: base directory of repositories without a
            `directory` setting.
        all_repos: every configured repository.
        preview: change nothing and connect to nothing.
        local: set the addresses of `origin` in the checkout.
        remote: check that the mirrors answer.
        ensure_remote: create missing remote repositories before that check.
        ensure_visibility: "private" or "public" to enforce it on the remote
            repositories, None to leave existing ones as they are.

    Returns:
        Whether everything was done and every checked mirror answers. A
        repository that is not cloned has no `origin` to set, so it is skipped.
    """

    def apply(repo: Repository, ctx: RepoMirrorContext) -> bool:
        done = not local or _setup_local(repo, ctx, preview)
        if remote:
            done &= _setup_remote(repo, ctx, preview, ensure_remote, ensure_visibility)
        return done

    return for_each(selected_repos, repositories_base_dir, all_repos, apply)
