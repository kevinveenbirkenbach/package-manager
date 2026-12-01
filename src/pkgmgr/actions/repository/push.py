from __future__ import annotations

import os
import re
import subprocess
import threading
from dataclasses import dataclass
from typing import Any

from pkgmgr.actions.repository._parallel import (
    RepoRef,
    resolve_repos,
    run_on_repos,
)
from pkgmgr.actions.repository._trusted import (
    CHECKOUT_FETCH_FLAGS,
    TRUSTED_FLAGS,
    PushRefusedError,
    Target,
    bases,
    copy_head,
    fetch_heads,
    file_url,
    open_target,
    redact_urls,
    tgit,
    tgit_bytes,
    trusted_env,
    trusted_repo,
    try_git,
    unpushed_signatures,
)
from pkgmgr.core.git import GitRunError, run
from pkgmgr.core.git.queries import UNSAFE_CONFIG, local_config

Repository = dict[str, Any]

# Re-signing opens pinentry; parallel pushes must not ask for the passphrase at once.
_SIGN_LOCK = threading.Lock()

_AUTHOR = re.compile(rb"(.*?) <([^>]*)> (\d+) ([+-]\d{4})")


@dataclass(frozen=True)
class _Push:
    extra_args: tuple[str, ...]
    refs: tuple[str, ...]
    rewrite: bool
    preview: bool
    old_tip: str | None


def refuse_unsafe_config(repo_dir: str) -> None:
    """
    Args:
      repo_dir: checkout about to be signed or pushed.

    Raises:
      PushRefusedError: the repository's own config, which an agent may have
        written, sets a key that makes git run a program or reroute the push.
        Signing and pushing never read that config, so this is only an early
        refusal; filter drivers stay allowed because git-lfs and git-crypt
        need them locally.

    """
    unsafe = local_config(repo_dir, UNSAFE_CONFIG)
    if unsafe:
        raise PushRefusedError(
            f"{repo_dir}: the repository config sets {', '.join(unsafe)}, which can "
            "run a program or reroute the push; unset it or move it to the global config"
        )


def _head_commit(target: Target) -> tuple[list[str], dict[str, str], bytes]:
    """
    Args:
      target: the copied checkout.

    Returns:
      The `git commit-tree` arguments that rebuild HEAD (encoding, tree,
      parents), its author as environment variables, and its message.

    Raises:
      PushRefusedError: HEAD has no tree or no parseable author.

    """
    fields, message = _commit_fields(target)
    author = _AUTHOR.fullmatch((fields.get(b"author") or [b""])[0])
    if not fields.get(b"tree") or author is None:
        raise PushRefusedError(
            f"{target.repo_dir}: cannot parse HEAD {target.head[:10]}"
        )
    name, email, stamp, zone = (os.fsdecode(part) for part in author.groups())
    args = [
        "-c",
        "i18n.commitEncoding="
        + os.fsdecode((fields.get(b"encoding") or [b"UTF-8"])[0]),
        "commit-tree",
        os.fsdecode(fields[b"tree"][0]),
        *(arg for p in fields.get(b"parent", []) for arg in ("-p", os.fsdecode(p))),
    ]
    env = {
        "GIT_AUTHOR_NAME": name,
        "GIT_AUTHOR_EMAIL": email,
        "GIT_AUTHOR_DATE": f"@{stamp} {zone}",
    }
    return args, env, message


def _commit_fields(target: Target) -> tuple[dict[bytes, list[bytes]], bytes]:
    header, _, message = tgit_bytes(
        target.tdir, "cat-file", "commit", target.head
    ).partition(b"\n\n")
    fields: dict[bytes, list[bytes]] = {}
    for line in header.split(b"\n"):
        key, _, value = line.partition(b" ")
        fields.setdefault(key, []).append(value)
    return fields, message


def _sign_head(target: Target) -> str:
    args, author, message = _head_commit(target)
    cmd = ["git", f"--git-dir={target.tdir}", *TRUSTED_FLAGS, *args, "-S"]
    with _SIGN_LOCK:
        result = subprocess.run(
            cmd,
            cwd=target.tdir,
            env=trusted_env(author),
            input=message,
            stdout=subprocess.PIPE,
            check=False,
        )
    signed = os.fsdecode(result.stdout).strip()
    if result.returncode != 0 or not signed:
        raise PushRefusedError(
            f"{target.repo_dir}: signing HEAD {target.head[:10]} failed"
        )
    tgit(target.tdir, "update-ref", "refs/pkgmgr/signed", signed)
    return signed


def _adopt(target: Target, signed: str) -> None:
    """
    Args:
      target: the checkout and its temporary repository.
      signed: the signed commit; fetched into the checkout, then its branch
        moves there. That fetch still reads the checkout's config, so
        CHECKOUT_FETCH_FLAGS pins every key that would fetch from elsewhere
        or run a program, in case the refuse-list check is stale.

    Raises:
      PushRefusedError: the branch moved away from HEAD while it was signed.

    """
    run(
        [
            *CHECKOUT_FETCH_FLAGS,
            "fetch",
            "--quiet",
            "--no-tags",
            "--no-write-fetch-head",
            "--no-recurse-submodules",
            "--upload-pack=git-upload-pack",
            "--",
            file_url(target.tdir),
            signed,
        ],
        cwd=target.repo_dir,
        scan=True,
    )
    try:
        run(
            [
                "update-ref",
                "-m",
                "pkgmgr push: sign HEAD",
                target.branch_ref,
                signed,
                target.head,
            ],
            cwd=target.repo_dir,
            scan=True,
        )
    except GitRunError as exc:
        raise PushRefusedError(
            f"{target.repo_dir}: {target.branch} moved away from {target.head[:10]} "
            f"while it was signed; left it where it is, signed {signed[:10]} is dropped"
        ) from exc


def sign_unpushed(repo_dir: str, *, preview: bool = False) -> None:
    """
    Args:
      repo_dir: checkout whose current branch is signed.
      preview: read and check as usual, but print the signing instead of doing it.

    """
    refuse_unsafe_config(repo_dir)
    with trusted_repo(repo_dir) as tdir:
        target = open_target(repo_dir, tdir)
        copy_head(target, tags=False)
        _tip, candidates = bases(target)
        base, signatures = unpushed_signatures(target, candidates)
        head = target.head
        older = sum(1 for sha, s in signatures.items() if sha != head and s != "G")
        if older:
            print(
                f"[push] WARN {older} older unsigned commit(s) in {base[:10]}..HEAD~ of "
                f"{repo_dir} stay unsigned: signing them would rewrite history"
            )
        if signatures.get(head, "G") == "G":
            return
        print(f"[push] Signing HEAD {head[:10]} in {repo_dir}")
        if preview:
            print(
                f"[PREVIEW] Would re-sign {head[:10]} with git commit-tree -S in a "
                f"temporary repository and move {target.branch_ref} of {repo_dir!r} to it"
            )
            return
        _adopt(target, _sign_head(target))


def _refuse_lost(target: Target, url: str, sha: str, keep: tuple[str, ...]) -> None:
    lost: set[str] | None = None
    for tip in keep:
        plus = {
            line[2:]
            for line in tgit(target.tdir, "cherry", tip, sha).splitlines()
            if line.startswith("+")
        }
        lost = plus if lost is None else lost & plus
    if lost:
        raise PushRefusedError(
            f"{redact_urls(url)}: {len(lost)} commit(s) exist only there, "
            "not overwritten: "
            f"{' '.join(s[:10] for s in sorted(lost))}; "
            "pass --rewrite for a deliberate history rewrite"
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
      refs: extra refs (e.g. a release tag) pushed to every URL.
      rewrite: replace commits of the old canonical tip; the fetch URL skips
        the cherry check, mirrors only refuse commits the old tip never had.
      preview: print the pushes instead of running them.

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
        ordered = sorted(target.push_urls, key=lambda u: u != target.fetch_url)
        for index, url in enumerate(ordered):
            if not _push_url(target, plan, index, url):
                failed.append(url)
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
    old_tip, candidates = bases(target)
    _base, signatures = unpushed_signatures(target, candidates)
    if not preview and target.head in signatures and signatures[target.head] != "G":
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


def _keep(target: Target, plan: _Push, canonical: bool) -> tuple[str, ...]:
    if canonical:
        return () if plan.rewrite else (target.head,)
    if plan.rewrite and plan.old_tip:
        return (target.head, plan.old_tip)
    return (target.head,)


def _push_url(target: Target, plan: _Push, index: int, url: str) -> bool:
    """
    Args:
      target: the copied checkout.
      plan: the push options and the canonical URL's old tip.
      index: position of the URL, naming its lease ref.
      url: the URL pushed to.

    Returns:
      False when a mirror failed; the failure is printed.

    Raises:
      GitRunError, PushRefusedError: the canonical URL failed.

    """
    canonical = url == target.fetch_url
    try:
        expect = _lease(target, plan, index, url)
        if expect and not plan.preview:
            _refuse_lost(target, url, expect, _keep(target, plan, canonical))
        cmd = [
            "push",
            "--follow-tags",
            "--no-recurse-submodules",
            "--no-verify",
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
        else:
            tgit(target.tdir, *cmd)
    except (GitRunError, PushRefusedError) as exc:
        if canonical:
            raise
        print(f"[push] FAILED {redact_urls(url)}\n{exc}")
        return False
    print(f"[push] {redact_urls(url)} <- {target.branch} {target.head[:10]}")
    if canonical and not plan.preview:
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
