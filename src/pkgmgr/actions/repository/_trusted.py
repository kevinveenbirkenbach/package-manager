from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from pkgmgr.core.git import GitRunError, run
from pkgmgr.core.git.run import DEFAULT_CONFIG, SCAN_FLAGS, _scan_env

PUSH_SCHEMES = ("https", "ssh")
_SCP_URL = re.compile(
    r"[A-Za-z0-9_][A-Za-z0-9._-]*@(?:[A-Za-z0-9][A-Za-z0-9.-]*|\[[0-9A-Fa-f:.]+\]):\S+"
)
_URL_USERINFO = re.compile(r"(?<=://)[^/?#\s]*@")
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


def try_git(repo_dir: str, *args: str) -> str | None:
    try:
        return run(list(args), cwd=repo_dir, scan=True)
    except GitRunError:
        return None


def _config_all(repo_dir: str, key: str) -> list[str]:
    values = try_git(repo_dir, "config", "-z", "--get-all", key)
    return values.split("\0")[:-1] if values else []


def file_url(path: str) -> str:
    return Path(os.path.abspath(path)).as_uri()


def redact_urls(text: str) -> str:
    """
    Args:
      text: a diagnostic that may name remote URLs.

    Returns:
      The text with the userinfo of every scheme URL, which may carry a
      password or token, replaced by `***`.

    """
    return _URL_USERINFO.sub("***@", text)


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


def _tgit_run(tdir: str, args: tuple[str, ...], local: bool) -> bytes:
    """
    Args:
      tdir: the temporary bare repository.
      args: the git arguments.
      local: also allow the file protocol, for transfers with the checkout.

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
        input=b"",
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


def tgit_bytes(tdir: str, *args: str) -> bytes:
    return _tgit_run(tdir, args, False)


def tgit(tdir: str, *args: str) -> str:
    return os.fsdecode(_tgit_run(tdir, args, False)).strip()


def tgit_local(tdir: str, *args: str) -> str:
    return os.fsdecode(_tgit_run(tdir, args, True)).strip()


def _ttry(tdir: str, *args: str) -> str | None:
    try:
        return tgit(tdir, *args) or None
    except GitRunError:
        return None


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


def _scheme_url_allowed(url: str) -> bool:
    if url.split("://", 1)[0] not in PUSH_SCHEMES:
        return False
    try:
        parts = urlsplit(url)
        host = parts.hostname or ""
        user = parts.username or ""
    except ValueError:
        return False
    return bool(host) and not host.startswith("-") and not user.startswith("-")


def url_allowed(url: str) -> bool:
    if any(ch.isspace() or not ch.isprintable() for ch in url):
        return False
    if "://" not in url:
        return _SCP_URL.fullmatch(url) is not None
    return _scheme_url_allowed(url)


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
    urls = _config_all(repo_dir, f"remote.{remote}.url")
    if not urls:
        raise PushRefusedError(f"{repo_dir}: remote {remote} has no URL")
    push_urls = tuple(_config_all(repo_dir, f"remote.{remote}.pushurl") or urls)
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


def fetch_heads(
    target: Target, url: str, names: list[str], prefix: str
) -> dict[str, str]:
    wanted = [f"refs/heads/{name}" for name in dict.fromkeys(names)]
    listed = tgit(target.tdir, "ls-remote", "--", url, *wanted).splitlines()
    present = {ln.partition("\t")[2] for ln in listed} & set(wanted)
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
        *(f"+{ref}:{prefix}/{ref}" for ref in sorted(present)),
    )
    return {
        ref[len("refs/heads/") :]: tgit(
            target.tdir, "rev-parse", "--verify", "--quiet", f"{prefix}/{ref}"
        )
        for ref in present
    }


def _upstream_branch(target: Target) -> tuple[str, str] | None:
    remote = try_git(
        target.repo_dir, "config", "--get", f"branch.{target.branch}.remote"
    )
    merge = try_git(target.repo_dir, "config", "--get", f"branch.{target.branch}.merge")
    if not remote or remote == "." or not (merge or "").startswith("refs/heads/"):
        return None
    return remote, merge[len("refs/heads/") :]


def _upstream_tip(target: Target) -> tuple[str | None, str | None]:
    upstream = _upstream_branch(target)
    if upstream is None:
        return None, None
    remote, name = upstream
    if remote == target.remote:
        return name, None
    urls = _config_all(target.repo_dir, f"remote.{remote}.url")
    if not urls or not url_allowed(urls[0]):
        return None, None
    try:
        return None, fetch_heads(target, urls[0], [name], "refs/pkgmgr/upstream").get(
            name
        )
    except GitRunError:
        return None, None


def bases(target: Target) -> tuple[str | None, list[str | None]]:
    """
    Returns:
      The push remote's tip of the branch, and the candidate bases in order:
      that tip, the upstream's tip, then the remote's main and master.

    """
    upstream_name, upstream_sha = _upstream_tip(target)
    names = [
        target.branch,
        *([upstream_name] if upstream_name else []),
        "main",
        "master",
    ]
    tips = fetch_heads(target, target.fetch_url, names, "refs/pkgmgr/base")
    upstream = tips.get(upstream_name) if upstream_name else upstream_sha
    return tips.get(target.branch), [
        tips.get(target.branch),
        upstream,
        tips.get("main"),
        tips.get("master"),
    ]


def unpushed_signatures(
    target: Target, candidates: list[str | None]
) -> tuple[str, dict[str, str]]:
    """
    Args:
      target: the copied checkout.
      candidates: bases as `bases` returns them; the first with a merge base wins.

    Returns:
      The merge base, and the `%G?` signature status of every commit after it.

    Raises:
      PushRefusedError: no candidate shares history with HEAD.

    """
    for tip in candidates:
        base = tip and _ttry(target.tdir, "merge-base", target.head, tip)
        if base:
            lines = tgit(
                target.tdir, "log", "--format=%H %G?", f"{base}..{target.head}"
            ).splitlines()
            return base, dict(line.split() for line in lines)
    raise PushRefusedError(
        f"{target.repo_dir}: no {target.remote}/{target.branch}, no upstream and no "
        f"{target.remote}/main or {target.remote}/master to sign against"
    )
