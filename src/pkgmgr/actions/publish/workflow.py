from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

from pkgmgr.actions.mirror.io import (
    MIRRORS,
    MirrorsFileError,
    read_mirrors_at,
    read_mirrors_file,
)
from pkgmgr.actions.mirror.types import Repository
from pkgmgr.core.credentials.resolver import ResolutionOptions, TokenResolver
from pkgmgr.core.credentials.types import CredentialError
from pkgmgr.core.text import visible

from .git_tags import chosen_tag, head_semver_tags, tagged_checkout
from .pypi_url import belongs_to, has_version, parse_pypi_project_url
from .types import PublishError, PyPITarget

UPLOAD_URLS = {
    "pypi.org": "https://upload.pypi.org/legacy/",
    "test.pypi.org": "https://test.pypi.org/legacy/",
}


def _child_env(repo_dir: str) -> dict[str, str]:
    """
    Args:
        repo_dir: absolute path of the repository being published.

    Returns:
        The environment for build and twine without pkgmgr's own variables and
        without PYTHONPATH entries inside repo_dir, so no repository file shadows
        build or twine. A build backend does not inherit a PKGMGR_* token, but it
        runs as the same user and can read what this user can, the environment of
        pkgmgr included.
    """
    env = {k: v for k, v in os.environ.items() if not k.startswith("PKGMGR_")}
    if "PYTHONPATH" in env:
        root = os.path.realpath(repo_dir)
        kept = [
            entry
            for entry in env["PYTHONPATH"].split(os.pathsep)
            if entry and os.path.commonpath([root, os.path.realpath(entry)]) != root
        ]
        if kept:
            env["PYTHONPATH"] = os.pathsep.join(kept)
        else:
            del env["PYTHONPATH"]
    return env


def _require_tool(module: str, cwd: str, env: dict[str, str]) -> None:
    """
    Args:
        module: the Python module run with -m.
        cwd: an empty private directory, so no file of the repository
            shadows the module on sys.path.
        env: the child environment from _child_env.

    Raises:
        PublishError: The module is missing.
    """
    try:
        subprocess.run(
            [sys.executable, "-m", module, "--help"],
            cwd=cwd,
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError) as exc:
        raise PublishError(
            f"Required Python module '{module}' is not available to "
            f"{sys.executable}. Install it via: "
            f"{sys.executable} -m pip install {module}"
        ) from exc


def _run_tool(module: str, *arguments: str, cwd: str, env: dict[str, str]) -> None:
    """
    Args:
        module: the Python module run with -m.
        arguments: its arguments.
        cwd: as in _require_tool.
        env: the environment of the child.

    Raises:
        PublishError: The module failed.
    """
    try:
        subprocess.run(
            [sys.executable, "-m", module, *arguments], cwd=cwd, env=env, check=True
        )
    except subprocess.CalledProcessError as exc:
        raise PublishError(
            f"'python -m {module}' failed with exit code {exc.returncode}; its "
            "output above says why."
        ) from exc


def pypi_target(repo_dir: str, commit: str = "") -> PyPITarget | None:
    """
    Args:
        repo_dir: directory of the repository.
        commit: a commit, or the full name of a tag, whose files count; those of
            the checkout without one.

    Returns:
        The PyPI project its MIRRORS file names, None when it names none.

    Raises:
        MirrorsFileError: The file cannot be used, or names several of them.
    """
    mirrors = (
        read_mirrors_at(repo_dir, commit) if commit else read_mirrors_file(repo_dir)
    )
    found = map(parse_pypi_project_url, mirrors.values())
    targets = [target for target in found if target]
    if len(targets) > 1:
        place = f" in {commit}" if commit else ""
        raise MirrorsFileError(
            f"{os.path.join(repo_dir, MIRRORS)}{place} names several PyPI projects, so "
            "pkgmgr cannot tell where to publish. Keep one of them."
        )
    return targets[0] if targets else None


def publish(
    repo: Repository,
    repo_dir: str,
    *,
    version_tag: str = "",
    preview: bool = False,
    **asking: bool,
) -> None:
    """
    Args:
        repo: the repository entry.
        repo_dir: its checkout.
        version_tag: the tag on HEAD to publish, empty for the highest one.
        preview: only say what would be uploaded.
        asking: whether somebody can be asked for the token, as interactive and
            allow_prompt of ResolutionOptions; both are so when they are left out.

    Raises:
        MirrorsFileError: As pypi_target raises it.
        PublishError: HEAD does not have the version tag.
        GitRunError, PublishError: As publish_tag raises them.
    """
    target = pypi_target(repo_dir)
    if target is None:
        print("[INFO] No PyPI mirror found. Skipping publish.")
        return

    tags = head_semver_tags(cwd=repo_dir)
    if not (tags or version_tag):
        print("[INFO] No version tag on HEAD. Skipping publish.")
        return

    tag = chosen_tag(tags, version_tag)
    print(f"[INFO] Publishing {target.project} for tag {tag}")

    if preview:
        print("[PREVIEW] Would build and upload to PyPI.")
        return

    options = ResolutionOptions(save_prompt_token_to_keyring=True, **asking)
    publish_tag(target, tag, repo_dir, options)


def publish_tag(
    target: PyPITarget, tag: str, repo_dir: str, options: ResolutionOptions
) -> None:
    """
    Args:
        target: the project that its files name.
        tag: a version tag, also of a commit that is not checked out.
        repo_dir: a checkout that has the tag.
        options: how the token may be looked up.

    Raises:
        GitRunError: As tagged_checkout raises it.
        PublishError: The package could not be built or uploaded.
    """
    root = os.path.abspath(repo_dir)
    with tempfile.TemporaryDirectory() as work:
        source = os.path.join(work, "source", os.path.basename(root))
        tagged_checkout(root, tag, source)
        _upload(target, tag, source, _child_env(root), options)

    print("[INFO] Publish completed.")


def _pypi_token(host: str, options: ResolutionOptions) -> str:
    """
    Args:
        host: the host of the project.
        options: how the token may be looked up.

    Returns:
        The token of the OS user, one for all of the user's projects.

    Raises:
        PublishError: There is none.
    """
    try:
        found = TokenResolver().get_token(
            provider_kind="pypi", host=host, owner=None, options=options
        )
    except CredentialError as exc:
        raise PublishError(str(exc)) from exc
    return found.token


def _upload(
    target: PyPITarget,
    tag: str,
    source: str,
    env: dict[str, str],
    options: ResolutionOptions,
) -> None:
    """
    Args:
        target: the PyPI target parsed from the mirror URL.
        tag: the version tag of the files to build.
        source: their absolute path, two levels below a private directory.
        env: the environment of the children from _child_env.
        options: how the token may be looked up.

    Raises:
        PublishError: A tool or the token is missing, the build or the upload
            failed, or the build made a package of another project or version.
    """
    out = tempfile.mkdtemp(prefix="out-", dir=Path(source).parent.parent)
    _require_tool("build", out, env)
    _require_tool("twine", out, env)

    _run_tool("build", "--outdir", out, source, cwd=out, env=env)

    artifacts = sorted(os.listdir(out))
    if not artifacts:
        raise PublishError("The build left no artifacts.")
    foreign = [name for name in artifacts if not belongs_to(name, target.project)]
    if foreign:
        raise PublishError(
            f"The build made {visible(', '.join(foreign))}, but {MIRRORS} names "
            f"the PyPI project {target.project}. Nothing was uploaded."
        )
    others = [name for name in artifacts if not has_version(name, tag)]
    if others:
        raise PublishError(
            f"The build made {visible(', '.join(others))}, but the tag is {tag}. "
            "Nothing was uploaded. Release the next version with that number in the "
            "files that the build reads."
        )

    token = _pypi_token(target.host, options)
    _run_tool(
        "twine",
        "upload",
        "--non-interactive",
        "--repository-url",
        UPLOAD_URLS[target.host],
        *(os.path.join(out, name) for name in artifacts),
        cwd=out,
        env={**env, "TWINE_USERNAME": "__token__", "TWINE_PASSWORD": token},
    )
