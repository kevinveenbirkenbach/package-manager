from __future__ import annotations

import os
import re
import subprocess
import threading

from pkgmgr.actions.repository._trusted import (
    CHECKOUT_FETCH_FLAGS,
    TRUSTED_FLAGS,
    PushRefusedError,
    Target,
    copy_head,
    file_url,
    open_target,
    refuse_unsafe_config,
    tgit,
    tgit_bytes,
    trusted_env,
    trusted_repo,
)
from pkgmgr.actions.repository.guards.published import (
    bases,
    held_elsewhere,
    unpushed_signatures,
)
from pkgmgr.core.git import GitRunError, run
from pkgmgr.core.git.run import CALLER_CONFIG

# Re-signing opens pinentry; parallel pushes must not ask for the passphrase at once.
_SIGN_LOCK = threading.Lock()

_COMMITTER = re.compile(rb"committer (.*?) ?<([^>]*)> \d+ [+-]\d{4}")

_NOT_GOOD = {
    "N": "git cannot check it; for an SSH key set gpg.ssh.allowedSignersFile",
    "U": "git does not know the key as yours; list it in "
    "gpg.ssh.allowedSignersFile, or trust it in gpg",
    "E": "gpg lacks the public key",
    "X": "the signature has expired",
    "Y": "the key has expired",
    "R": "the key was revoked",
}


def _commit_parts(target: Target, sha: str) -> tuple[list[bytes], bytes]:
    """
    Args:
      target: the checkout and its temporary repository.
      sha: the commit to read.

    Returns:
      Its header fields, each with its continuation lines, and its message.

    """
    header, _, message = tgit_bytes(target.tdir, "cat-file", "commit", sha).partition(
        b"\n\n"
    )
    return re.split(rb"\n(?! )", header), message


def _but_signature(target: Target, sha: str) -> tuple[list[bytes], bytes]:
    fields, message = _commit_parts(target, sha)
    return [f for f in fields if not f.startswith((b"committer ", b"gpgsig"))], message


def _own_committer(target: Target) -> dict[str, str]:
    """
    Args:
      target: the copied checkout.

    Returns:
      The committer of HEAD as environment variables; signing keeps it, so an
      address set for this repository only does not turn into the global one.

    Raises:
      PushRefusedError: HEAD is not the work of the checkout's own identity.

    """
    fields, _message = _commit_parts(target, target.head)
    found = next(filter(None, map(_COMMITTER.fullmatch, fields)), None)
    if found is None:
        raise PushRefusedError(
            f"{target.repo_dir}: cannot parse HEAD {target.head[:10]}"
        )
    name, email = (os.fsdecode(part) for part in found.groups())
    ident = run(
        ["var", "GIT_COMMITTER_IDENT"],
        cwd=target.repo_dir,
        scan=True,
        config_view=CALLER_CONFIG,
    )
    own = ident[ident.rindex("<") + 1 : ident.rindex(">")]
    if email.lower() != own.lower():
        raise PushRefusedError(
            f"{target.repo_dir}: HEAD {target.head[:10]} is unsigned and was committed "
            f"by {email!r}, not by {own!r}; signing would rewrite somebody else's "
            "commit. Add a commit of your own, take it over with `git commit --amend "
            "--no-edit`, or pass --no-sign to push it as it is"
        )
    return {"GIT_COMMITTER_NAME": name, "GIT_COMMITTER_EMAIL": email}


def _amend(target: Target, committer: dict[str, str]) -> str:
    """
    Args:
      target: the copied checkout.
      committer: the committer of the new commit.

    Returns:
      HEAD amended with a signature. git builds it in the temporary
      repository, with an empty work tree and none of the checkout's config,
      so it keeps every header, also ones pkgmgr does not know.

    Raises:
      PushRefusedError: git could not sign.

    """
    worktree = os.path.join(target.tdir, "worktree")
    os.mkdir(worktree)
    tgit(target.tdir, "update-ref", "--no-deref", "HEAD", target.head)
    tgit(target.tdir, "read-tree", target.head)
    fields, _message = _commit_parts(target, target.head)
    encoding = next((f[9:] for f in fields if f.startswith(b"encoding ")), b"UTF-8")
    cmd = [
        "git",
        f"--git-dir={target.tdir}",
        f"--work-tree={worktree}",
        *TRUSTED_FLAGS,
        "-c",
        f"i18n.commitEncoding={os.fsdecode(encoding)}",
        "commit",
        "--amend",
        "--no-edit",
        "--allow-empty",
        "--allow-empty-message",
        "--cleanup=verbatim",
        "--no-verify",
        "--quiet",
        "-S",
    ]
    with _SIGN_LOCK:
        result = subprocess.run(
            cmd,
            cwd=worktree,
            env=trusted_env(committer),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            check=False,
        )
    if result.returncode != 0:
        raise PushRefusedError(
            f"{target.repo_dir}: signing HEAD {target.head[:10]} failed"
        )
    return tgit(target.tdir, "rev-parse", "--verify", "HEAD")


def _sign_head(target: Target, committer: dict[str, str]) -> str:
    """
    Args:
      target: the copied checkout.
      committer: HEAD's committer, as `_own_committer` returns it.

    Returns:
      HEAD signed: the same commit but for the signature and the commit date.

    Raises:
      PushRefusedError: signing failed or changed anything else, or git does
        not rate the new signature as good, so every push would sign again.

    """
    signed = _amend(target, committer)
    if _but_signature(target, signed) != _but_signature(target, target.head):
        raise PushRefusedError(
            f"{target.repo_dir}: signing HEAD {target.head[:10]} would change more "
            f"than its signature; {target.branch} stays as it is"
        )
    status = tgit(target.tdir, "log", "-1", "--format=%G?", signed)
    if status == "G":
        return signed
    reason = "see %G? in `git help log`"
    if status in _NOT_GOOD:
        reason = _NOT_GOOD[status]
    raise PushRefusedError(
        f"{target.repo_dir}: git does not accept the new signature of HEAD "
        f"{target.head[:10]}: {reason} (status {status}). {target.branch} stays as "
        "it is; --no-sign pushes without a signature"
    )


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


def _report(target: Target, tip: str | None, signatures: dict[str, str]) -> None:
    head = target.head
    older = sum(1 for sha, s in signatures.items() if sha != head and s != "G")
    if older:
        print(
            f"[push] WARN {older} older unsigned commit(s) below HEAD of "
            f"{target.repo_dir} stay unsigned: signing them would rewrite history"
        )
    if head not in signatures and head != tip:
        print(
            f"[push] {target.remote} or the upstream of {target.branch} has HEAD "
            f"{head[:10]} of {target.repo_dir} already; it is pushed as it is, not "
            "signed again"
        )


def sign_unpushed(repo_dir: str, *, preview: bool = False) -> None:
    """
    Args:
      repo_dir: checkout whose current branch is signed.
      preview: read and check as usual, but print the signing instead of doing it.

    Raises:
      PushRefusedError: HEAD is new and has no good signature, and cannot get
        one; the branch then stays as it is.

    """
    refuse_unsafe_config(repo_dir)
    with trusted_repo(repo_dir) as tdir:
        target = open_target(repo_dir, tdir)
        copy_head(target, tags=False)
        tip, published = bases(target)
        signatures = unpushed_signatures(target, published)
        _report(target, tip, signatures)
        head = target.head
        if signatures.get(head, "G") == "G":
            return
        committer = _own_committer(target)
        elsewhere = held_elsewhere(target)
        if elsewhere:
            print(
                f"[push] WARN HEAD {head[:10]} is on {', '.join(elsewhere)}, but not "
                f"on {target.remote}: the signed commit here will differ from that "
                "one. --no-sign pushes it unchanged"
            )
        print(f"[push] Signing HEAD {head[:10]} in {repo_dir}")
        if preview:
            print(
                f"[PREVIEW] Would sign {head[:10]} again in a temporary repository and "
                f"move {target.branch_ref} of {repo_dir!r} to the new commit"
            )
            return
        _adopt(target, _sign_head(target, committer))
