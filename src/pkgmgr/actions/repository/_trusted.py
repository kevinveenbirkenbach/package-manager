from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from pkgmgr.core.git import GitRunError, run
from pkgmgr.core.git.queries import (
    UNSAFE_CONFIG,
    get_config_values,
    local_config,
)
from pkgmgr.core.git.run import DEFAULT_CONFIG, SCAN_FLAGS, _scan_env
from pkgmgr.core.git.urls import PUSH_SCHEMES, redact_urls, url_allowed

TRUSTED_FLAGS = (
    *SCAN_FLAGS,
    "-c",
    "protocol.allow=never",
    *(
        arg
        for scheme in PUSH_SCHEMES
        for arg in ("-c", f"protocol.{scheme}.allow=always")
    ),
    "-c",
    "transfer.bundleURI=false",
    "-c",
    "submodule.recurse=false",
    "-c",
    "fetch.recurseSubmodules=false",
)
HEADS = "refs/heads/"
TAGS = "refs/tags/"
_FILE_PROTOCOL = ("-c", "protocol.file.allow=always")
CHECKOUT_FETCH_FLAGS = (
    "-c",
    "protocol.allow=never",
    *_FILE_PROTOCOL,
    "-c",
    "fetch.bundleURI=",
    "-c",
    "transfer.bundleURI=false",
    "-c",
    "core.alternateRefsCommand=true",
    "-c",
    "submodule.recurse=false",
    "-c",
    "fetch.recurseSubmodules=false",
)


class PushRefusedError(RuntimeError):
    pass


@dataclass(frozen=True)
class Target:
    repo_dir: str
    tdir: str
    branch: str
    head: str
    remote: str
    fetch_url: str
    push_urls: tuple[str, ...]

    @property
    def branch_ref(self) -> str:
        return f"refs/heads/{self.branch}"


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
            "run a program or reroute the push; unset it or move it to the global "
            "config"
        )


def try_git(repo_dir: str, *args: str) -> str | None:
    try:
        return run(list(args), cwd=repo_dir, scan=True)
    except GitRunError:
        return None


def file_url(path: str) -> str:
    return Path(os.path.abspath(path)).as_uri()


def trusted_env(extra: dict[str, str]) -> dict[str, str]:
    """
    Args:
      extra: variables set on top, e.g. the author of a re-signed commit.

    Returns:
      The environment of every git call in the temporary repository: no
      inherited `GIT_*` variable, the system and passwd-home global config,
      no replace objects, prompts and askpass helpers left to that config.

    """
    env = _scan_env(False, DEFAULT_CONFIG)
    env.pop("GIT_TERMINAL_PROMPT", None)
    env.pop("GIT_ASKPASS", None)
    return {**env, **extra}


def _tgit_run(
    tdir: str, args: tuple[str, ...], local: bool, stdin: bytes = b""
) -> bytes:
    """
    Args:
      tdir: the temporary bare repository.
      args: the git arguments.
      local: also allow the file protocol, for transfers with the checkout.
      stdin: what git reads from its standard input.

    Returns:
      The raw stdout.

    Raises:
      GitRunError: git failed.

    """
    cmd = [
        "git",
        f"--git-dir={tdir}",
        *TRUSTED_FLAGS,
        *(_FILE_PROTOCOL if local else ()),
        *args,
    ]
    result = subprocess.run(
        cmd,
        cwd=tdir,
        env=trusted_env({}),
        input=stdin,
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        raise GitRunError(
            redact_urls(
                f"Git command failed in {tdir!r}: {' '.join(cmd)}\n"
                f"Exit code: {result.returncode}\n"
                f"STDERR:\n{os.fsdecode(result.stderr)}"
            )
        )
    return result.stdout


def tgit_bytes(tdir: str, *args: str, stdin: bytes = b"") -> bytes:
    return _tgit_run(tdir, args, False, stdin)


def tgit(tdir: str, *args: str) -> str:
    return os.fsdecode(_tgit_run(tdir, args, False)).strip()


def tgit_local(tdir: str, *args: str) -> str:
    return os.fsdecode(_tgit_run(tdir, args, True)).strip()


@contextmanager
def trusted_repo(repo_dir: str) -> Iterator[str]:
    tdir = tempfile.mkdtemp(prefix="pkgmgr-push-")
    try:
        object_format = try_git(repo_dir, "config", "--get", "extensions.objectFormat")
        tgit(
            tdir,
            "init",
            "--quiet",
            "--bare",
            "--template=",
            *((f"--object-format={object_format}",) if object_format else ()),
        )
        yield tdir
    finally:
        shutil.rmtree(tdir, ignore_errors=True)


def _listed_head(repo_dir: str, tdir: str) -> tuple[str, str]:
    symrefs: dict[str, str] = {}
    refs: dict[str, str] = {}
    listed = tgit_local(tdir, "ls-remote", "--symref", "--", file_url(repo_dir))
    for line in listed.splitlines():
        value, _, name = line.partition("\t")
        if value.startswith("ref: "):
            symrefs[name] = value[len("ref: ") :]
        else:
            refs[name] = value
    target = symrefs.get("HEAD", "")
    if "HEAD" not in refs or not target.startswith("refs/heads/"):
        raise PushRefusedError(f"{repo_dir}: detached HEAD, nothing to push")
    return target[len("refs/heads/") :], refs["HEAD"]


def _push_remote(repo_dir: str, branch: str) -> str:
    return (
        try_git(repo_dir, "config", "--get", f"branch.{branch}.pushRemote")
        or try_git(repo_dir, "config", "--get", "remote.pushDefault")
        or try_git(repo_dir, "config", "--get", f"branch.{branch}.remote")
        or "origin"
    )


def open_target(repo_dir: str, tdir: str) -> Target:
    """
    Args:
      repo_dir: the checkout, read through upload-pack and `git config`.
      tdir: the temporary bare repository.

    Returns:
      The checkout's current branch, its HEAD and the push remote's URLs.

    Raises:
      PushRefusedError: detached HEAD, no URL, or a URL that is not https,
        ssh or user@host:path.

    """
    branch, head = _listed_head(repo_dir, tdir)
    remote = _push_remote(repo_dir, branch)
    urls = get_config_values(f"remote.{remote}.url", cwd=repo_dir)
    if not urls:
        raise PushRefusedError(f"{repo_dir}: remote {remote} has no URL")
    push_urls = tuple(
        get_config_values(f"remote.{remote}.pushurl", cwd=repo_dir) or urls
    )
    for url in (urls[0], *push_urls):
        if not url_allowed(url):
            raise PushRefusedError(
                f"{repo_dir}: remote {remote} URL {redact_urls(repr(url))} is not "
                "https, ssh or user@host:path; local paths and other transports are "
                "not pushed to"
            )
    return Target(repo_dir, tdir, branch, head, remote, urls[0], push_urls)


def copy_head(target: Target, *, tags: bool) -> None:
    tgit_local(
        target.tdir,
        "fetch",
        "--quiet",
        "--no-tags",
        "--no-write-fetch-head",
        "--no-recurse-submodules",
        "--",
        file_url(target.repo_dir),
        target.head,
        *(("+refs/tags/*:refs/tags/*",) if tags else ()),
    )


def list_refs(target: Target, url: str, *kinds: str) -> dict[str, str]:
    """
    Args:
      target: the checkout and its temporary repository.
      url: the remote that is asked.
      kinds: `--heads` for its branches, `--tags` for its tags.

    Returns:
      The full name of every such ref with the commit it points to; an
      annotated tag counts as the commit it names.

    """
    lines = tgit(target.tdir, "ls-remote", *kinds, "--", url).splitlines()
    named = (line.partition("\t") for line in lines)
    return {ref.removesuffix("^{}"): sha for sha, tab, ref in named if tab}


def fetch_refs(
    target: Target, url: str, refs: list[str], prefix: str, listed: dict[str, str]
) -> dict[str, str]:
    """
    Args:
      target: the checkout and its temporary repository.
      url: the remote that is fetched from.
      refs: the full names wanted; one the remote lacks is left out.
      prefix: the ref namespace of the temporary repository they are put into.
      listed: what `list_refs` returned for that remote.

    Returns:
      The fetched refs with their commits.

    """
    present = sorted({ref for ref in refs if ref in listed})
    if not present:
        return {}
    tgit(
        target.tdir,
        "fetch",
        "--quiet",
        "--no-tags",
        "--no-write-fetch-head",
        "--no-recurse-submodules",
        "--",
        url,
        *(f"+{ref}:{prefix}/{ref}" for ref in present),
    )
    return {
        ref: tgit(
            target.tdir,
            "rev-parse",
            "--verify",
            "--quiet",
            f"{prefix}/{ref}^{{commit}}",
        )
        for ref in present
    }


def fetch_heads(
    target: Target, url: str, names: list[str], prefix: str
) -> dict[str, str]:
    """
    Args:
      target: the checkout and its temporary repository.
      url: the remote that is fetched from.
      names: the branches wanted; one the remote lacks is left out.
      prefix: the ref namespace of the temporary repository they are put into.

    Returns:
      The fetched branches with their commits.

    """
    refs = [f"{HEADS}{name}" for name in names]
    listed = list_refs(target, url, "--heads")
    fetched = fetch_refs(target, url, refs, prefix, listed)
    return {ref[len(HEADS) :]: sha for ref, sha in fetched.items()}
