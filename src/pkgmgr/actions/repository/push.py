from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

from pkgmgr.actions.repository._parallel import (
    RepoRef,
    resolve_repos,
    run_on_repos,
)
from pkgmgr.actions.repository._trusted import (
    PushRefusedError,
    Target,
    copy_head,
    fetch_heads,
    open_target,
    refuse_unsafe_config,
    tgit,
    trusted_repo,
    try_git,
)
from pkgmgr.actions.repository.guards.published import (
    bases,
    lost_commits,
    unpushed_signatures,
)
from pkgmgr.actions.repository.guards.signing import sign_unpushed
from pkgmgr.core.git import GitRunError, run
from pkgmgr.core.git.urls import redact_urls, same_repository

Repository = dict[str, Any]


@dataclass(frozen=True)
class _Push:
    extra_args: tuple[str, ...]
    refs: tuple[str, ...]
    rewrite: bool
    preview: bool
    old_tip: str | None


def _lost(target: Target, plan: _Push, url: str, old: str) -> set[str]:
    """
    Args:
      target: the checkout and its temporary repository.
      plan: the push options and the canonical URL's old tip.
      url: the remote pushed to.
      old: its tip of the branch.

    Returns:
      The commits of `old` whose work the push would lose. A rewrite may
      replace all on the canonical URL, on a mirror only what the canonical
      URL had as well.

    """
    keep = [target.head]
    if plan.rewrite:
        if url == target.fetch_url:
            return set()
        keep += filter(None, [plan.old_tip])
    return set.intersection(*(lost_commits(target, tip, old) for tip in keep))


def _refuse_lost(target: Target, plan: _Push, url: str, old: str) -> None:
    lost = _lost(target, plan, url, old)
    if lost:
        rewritten = replace(plan, rewrite=True)
        rewrite_helps = not plan.refs and not _lost(target, rewritten, url, old)
        raise PushRefusedError(
            f"{redact_urls(url)}: {len(lost)} commit(s) exist only there, "
            "not overwritten: "
            f"{' '.join(s[:10] for s in sorted(lost))}; fetch and merge them"
            + (", or pass --rewrite to replace them" if rewrite_helps else "")
        )


def push_branch(
    repo_dir: str,
    extra_args: list[str],
    *,
    sign: bool,
    refs: tuple[str, ...] = (),
    rewrite: bool = False,
    preview: bool = False,
) -> None:
    """
    Args:
      repo_dir: checkout whose current branch is pushed.
      extra_args: flags appended to every `git push`.
      sign: refuse an unpushed, unsigned HEAD; False pushes it as it is.
      refs: extra refs (e.g. a release tag) pushed to every URL, together
        with the branch or not at all; when the first URL refuses them, no other
        gets them.
      rewrite: replace commits of the old canonical tip; the fetch URL skips
        the check for lost commits, mirrors only refuse commits the old tip
        never had.
      preview: check as usual, but print the pushes instead of running them.

    """
    refuse_unsafe_config(repo_dir)
    with trusted_repo(repo_dir) as tdir:
        target = open_target(repo_dir, tdir)
        copy_head(target, tags=True)
        old_tip = _old_tip(target, sign, preview)
        plan = _Push(tuple(extra_args), refs, rewrite, preview, old_tip)
        if target.fetch_url not in target.push_urls:
            print(
                f"[push] WARN {target.remote}: fetch URL is no pushurl; every URL is "
                "leased as a mirror, tracking ref and upstream stay untouched"
            )
        failed: list[str] = []
        server = target.fetch_url
        ordered = sorted(
            target.push_urls,
            key=lambda u: (u != server, not same_repository(u, server)),
        )
        for index, url in enumerate(ordered):
            if not _push_url(target, plan, index, url):
                failed.append(url)
                if refs and index == 0:
                    break
    if failed:
        raise PushRefusedError(
            f"{repo_dir}: push failed for {redact_urls(', '.join(failed))}"
        )


def _old_tip(target: Target, sign: bool, preview: bool) -> str | None:
    """
    Args:
      target: the copied checkout.
      sign: also refuse an unpushed, unsigned HEAD.
      preview: skip that refusal.

    Returns:
      The canonical URL's branch tip, or None when it has no such branch.

    """
    if not sign:
        return fetch_heads(
            target, target.fetch_url, [target.branch], "refs/pkgmgr/base"
        ).get(target.branch)
    old_tip, published = bases(target)
    signatures = unpushed_signatures(target, published)
    if not preview and signatures.get(target.head, "G") != "G":
        raise PushRefusedError(
            f"{target.repo_dir}: HEAD {target.head[:10]} is unsigned; "
            "run `pkgmgr push` to sign it"
        )
    return old_tip


def _lease(target: Target, plan: _Push, index: int, url: str) -> str:
    if url == target.fetch_url:
        return plan.old_tip or ""
    tips = fetch_heads(target, url, [target.branch], f"refs/pkgmgr/lease/{index}")
    return tips.get(target.branch) or ""


def _push_url(target: Target, plan: _Push, index: int, url: str) -> bool:
    """
    Args:
      target: the copied checkout.
      plan: the push options and the canonical URL's old tip.
      index: position of the URL, naming its lease ref.
      url: the URL pushed to.

    Returns:
      False when a mirror failed, or would in a preview; that is printed.

    Raises:
      GitRunError, PushRefusedError: the canonical URL failed.

    """
    canonical = url == target.fetch_url
    try:
        expect = _lease(target, plan, index, url)
        if expect:
            _refuse_lost(target, plan, url, expect)
        cmd = [
            "push",
            "--no-recurse-submodules",
            "--no-verify",
            *(["--atomic"] if plan.refs else []),
            f"--force-with-lease={target.branch_ref}:{expect}",
            *plan.extra_args,
            "--",
            url,
            f"{target.head}:{target.branch_ref}",
            *plan.refs,
        ]
        if plan.preview:
            print(
                f"[PREVIEW] Would run in a temporary copy of {target.repo_dir!r}: "
                f"git {redact_urls(' '.join(cmd))}"
            )
            return True
        tgit(target.tdir, *cmd)
    except (GitRunError, PushRefusedError) as exc:
        if canonical:
            raise
        print(f"[push] FAILED {redact_urls(url)}\n{exc}")
        return False
    print(f"[push] {redact_urls(url)} <- {target.branch} {target.head[:10]}")
    if canonical:
        _track(target)
    return True


def _track(target: Target) -> None:
    tracking = f"refs/remotes/{target.remote}/{target.branch}"
    run(["update-ref", tracking, target.head], cwd=target.repo_dir, scan=True)
    upstream = f"{target.branch}@{{upstream}}"
    if not try_git(target.repo_dir, "rev-parse", "--abbrev-ref", upstream):
        run(
            [
                "branch",
                f"--set-upstream-to={target.remote}/{target.branch}",
                target.branch,
            ],
            cwd=target.repo_dir,
            scan=True,
        )


def _push_one(
    repo_dir: str, extra_args: list[str], sign: bool, rewrite: bool, preview: bool
) -> tuple[bool, str]:
    try:
        if sign:
            sign_unpushed(repo_dir, preview=preview)
        push_branch(repo_dir, extra_args, sign=sign, rewrite=rewrite, preview=preview)
        return (True, "")
    except (GitRunError, PushRefusedError) as exc:
        return (False, str(exc))


def push_repo_dirs(
    repos: list[RepoRef],
    extra_args: list[str],
    preview: bool,
    sign: bool,
    jobs: int = 1,
    rewrite: bool = False,
) -> None:
    run_on_repos(
        repos,
        lambda rd: _push_one(rd, extra_args, sign, rewrite, preview),
        jobs=jobs,
        op_name="push",
    )


def push_in_parallel(
    selected_repos: list[Repository],
    repositories_base_dir: str,
    all_repos: list[Repository],
    extra_args: list[str],
    preview: bool,
    sign: bool,
    jobs: int = 1,
    rewrite: bool = False,
) -> None:
    push_repo_dirs(
        resolve_repos(selected_repos, repositories_base_dir, all_repos),
        extra_args,
        preview,
        sign,
        jobs=jobs,
        rewrite=rewrite,
    )
