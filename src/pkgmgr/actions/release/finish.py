from __future__ import annotations

import os
import re
import tempfile
from pathlib import Path

from pkgmgr.actions.repository._trusted import push_remote
from pkgmgr.actions.repository.push import push_branch, refuse_unsafe_config
from pkgmgr.core.git import GitRunError, run
from pkgmgr.core.git.commands import fetch, tag_annotated
from pkgmgr.core.git.queries import (
    get_current_branch,
    get_tags,
    get_upstream_remote,
)
from pkgmgr.core.text import visible
from pkgmgr.core.version.semver import SemVer, find_latest_version
from pkgmgr.core.version.source import pyproject_version

from .files import named_versions, newest_entry
from .git_ops import (
    MAIN_BRANCHES,
    ensure_clean_and_synced,
    ensure_tree,
    listed_files,
    move_latest,
    server_refs,
)
from .options import ReleaseOptions
from .versioning import declared_versions

PREPARE_FIRST = (
    "Write the next version with 'pkgmgr release <type> --prepare' and merge it first."
)
PACKAGING = re.compile(
    r"pyproject\.toml|Cargo\.toml|flake\.nix|(packaging/arch/)?PKGBUILD"
    r"|(packaging/)?debian/(changelog|control)|(packaging/fedora/)?[^/]+\.spec"
)


def sync_main(preview: bool) -> None:
    """
    Args:
        preview: fetch and pull nothing.

    Raises:
        RuntimeError: the main branch is not checked out, it belongs to another
            remote than origin, or a tracked file is modified.
    """
    refuse_unsafe_config(".")
    branch = get_current_branch()
    if branch not in MAIN_BRANCHES:
        raise RuntimeError(
            "The tag belongs on the main branch. Check that branch out after the "
            "merge and run --finish there."
        )
    for remote in (get_upstream_remote(cwd="."), push_remote(".", branch)):
        if remote not in (None, "origin"):
            raise RuntimeError(
                f"A release goes to origin, but {branch} belongs to {remote} here. "
                "Release in a clone of the repository itself."
            )
    ensure_clean_and_synced(preview=preview)
    if get_upstream_remote(cwd=".") is None:
        fetch("origin", tags=True, force=True, preview=preview)


def _tags_of_server() -> dict[str, str]:
    """
    Returns:
        Every tag of the server with the commit it marks.

    Raises:
        RuntimeError: the main branch here is not the one of the server.
    """
    branch = get_current_branch()
    main = f"refs/heads/{branch}"
    commits = server_refs(main, "refs/tags/*")
    if commits.pop(main, None) != run(["rev-parse", "HEAD"]):
        raise RuntimeError(
            f"Your {branch} is not the {branch} of the server, so nothing was "
            "tagged. Run 'git pull --ff-only' and repeat. Commits that only you "
            "have get there through a pull request."
        )
    return {ref.removeprefix("refs/tags/"): commit for ref, commit in commits.items()}


def _text_at(commit: str, path: str) -> str:
    """
    Args:
        commit: a commit of the main branch.
        path: a file of the checkout.

    Returns:
        The text of that file in the commit, empty when it is not there.

    Raises:
        RuntimeError: the text cannot be read.
    """
    try:
        return run(["show", f"{commit}:./{os.path.relpath(path)}"])
    except GitRunError:
        return ""
    except UnicodeDecodeError as exc:
        raise RuntimeError(f"{path} cannot be read: {exc}.") from exc


def _has_entry(commit: str, entry: tuple[SemVer, str], changelog_path: str) -> bool:
    try:
        return newest_entry(_text_at(commit, changelog_path)) == entry
    except RuntimeError:
        return False


def _commits_since(entry: tuple[SemVer, str], changelog_path: str) -> list[str]:
    """
    Args:
        entry: the version and the text of the newest changelog entry.
        changelog_path: that changelog.

    Returns:
        The commits of the main branch, the oldest first, that have the entry as
        it is now. The first one is the merge of the pull request that brought
        its heading, or of a later one that changed its text.

    Raises:
        RuntimeError: the history here does not show it.
    """
    version = entry[0]
    if run(["rev-parse", "--is-shallow-repository"]) == "true":
        raise RuntimeError(
            "This clone has only a part of the history, so it does not show which "
            f"commit brought version {version}. Fetch all of it with "
            "'git fetch --unshallow'."
        )
    heading = rf"^##[[:space:]]+\[v?{re.escape(str(version))}\]"
    first = run(
        [
            "log",
            "-1",
            "--no-show-signature",
            "--no-textconv",
            "--first-parent",
            "--diff-merges=first-parent",
            "--no-patch",
            "--format=%H",
            "--pickaxe-regex",
            f"-S{heading}",
            "--",
            changelog_path,
        ]
    )
    if not first:
        raise RuntimeError(f"No commit here brought the heading of version {version}.")
    later = run(["rev-list", "--first-parent", "--reverse", f"{first}..HEAD"])
    commits = [
        commit
        for commit in [first, *later.split()]
        if _has_entry(commit, entry, changelog_path)
    ]
    if first not in commits:
        print(
            f"[INFO] The entry of version {version} was changed after commit "
            f"{first[:10]} brought it, so that commit does not get the tag."
        )
    return commits


def _refuse_two_entries(changelog: str, tags: dict[str, str]) -> None:
    """
    Args:
        changelog: the text of the changelog on the main branch.
        tags: the tags of the server.

    Raises:
        RuntimeError: more than one of its versions waits for a tag, as after two
            pull requests that each prepared one.
    """
    released = find_latest_version(tags)
    named = named_versions(changelog)
    waiting = [v for v in named if released is None or v > released[1]]
    if len(waiting) > 1:
        raise RuntimeError(
            f"CHANGELOG.md names the versions {', '.join(map(str, waiting))}, and the "
            "server has no tag for any of them. A release has one entry: join what is "
            "new under the highest of them through a pull request. A version that was "
            "released without a tag gets it with 'git tag -a <tag> <commit>' and "
            "'git push origin <tag>'."
        )


def _tagged_commit(tags: dict[str, str], version: SemVer) -> str | None:
    """
    Args:
        tags: the tags of the server with the commits they mark.
        version: the version of the newest changelog entry.

    Returns:
        The commit that has the tag of the version on the server already, as
        after a try that stopped halfway, which leaves `latest` on another
        commit; None when the version has no tag yet.

    Raises:
        RuntimeError: the server has this or a higher version already.
    """
    released = find_latest_version(tags)
    if released is None or version > released[1]:
        return None
    tagged = tags.get(version.to_tag())
    if version < released[1] or tagged in (None, tags.get("latest")):
        raise RuntimeError(
            f"The newest version in CHANGELOG.md is {version}, and {released[0]} is "
            f"released already. {PREPARE_FIRST}"
        )
    print(f"[INFO] {released[0]} is tagged already, going on with what is missing.")
    return tagged


def _packaged_versions(commit: str) -> dict[str, str]:
    """
    Args:
        commit: a commit of the main branch.

    Returns:
        The version that each packaging file of that commit gives the project,
        without the number of the package that some add. One that is no UTF-8
        text is left out, as when a release writes them, and so is a spec file
        whose name is no UTF-8. pyproject.toml, which holds the name of the
        project, is not among them.
    """
    files = listed_files("ls-tree", "-r", "--name-only", commit)
    with tempfile.TemporaryDirectory() as folder:
        copy = os.path.join(folder, os.path.basename(os.getcwd()))
        for path in filter(PACKAGING.fullmatch, files):
            try:
                text = _text_at(commit, path)
            except RuntimeError:
                continue
            if text:
                target = Path(copy, path)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(text, encoding="utf-8")
        named = declared_versions(copy)
        named.pop("pyproject.toml", None)
        return named


def _refuse_other_versions(
    commit: str, version: SemVer, options: ReleaseOptions, packaged: dict[str, str]
) -> None:
    """
    Args:
        commit: a commit of the main branch.
        version: the version it should have.
        options: names pyproject.toml.
        packaged: the versions that its packaging files name.

    Raises:
        RuntimeError: pyproject.toml is not valid, or a file names another
            version.
    """
    try:
        declared = pyproject_version(
            options.pyproject_path, lambda path: _text_at(commit, path)
        )
    except ValueError as exc:
        raise RuntimeError(f"pyproject.toml is not valid: {exc}.") from exc
    named = dict(packaged)
    if declared is not None:
        named["pyproject.toml"] = declared
    others = [
        f"{name} {visible(found)}"
        for name, found in named.items()
        if found != str(version)
    ]
    if others:
        raise RuntimeError(
            f"CHANGELOG.md names version {version}, {', '.join(others)}."
        )


def _choose_commit(entry: tuple[SemVer, str], options: ReleaseOptions) -> str:
    """
    Args:
        entry: the version and the text of the newest changelog entry.
        options: the files and the audited tree.

    Returns:
        The first commit of the main branch that has this entry, the audited
        tree and files that agree.

    Raises:
        RuntimeError: none is like that, or the entry has no text.
    """
    version, text = entry
    if not text:
        raise RuntimeError(
            f"CHANGELOG.md says nothing about version {version}, and the tag needs a "
            "text. Add it through a pull request."
        )
    commits = _commits_since(entry, options.changelog_path)
    expected = options.expect_tree
    if expected is not None:
        trees = run(["rev-parse", *(f"{commit}^{{tree}}" for commit in commits)])
        pairs = zip(commits, trees.split())
        commits = [commit for commit, tree in pairs if tree == expected]
    problem = (
        f"No commit that has the entry of version {version} as it is now has the "
        f"expected tree {expected}; refusing to release an unaudited tree"
    )
    for commit in commits:
        packaged = _packaged_versions(commit)
        try:
            _refuse_other_versions(commit, version, options, packaged)
        except RuntimeError as exc:
            problem = f"{exc} Correct that through a pull request."
        else:
            return commit
    raise RuntimeError(problem)


def _check_tagged(commit: str, version: SemVer, options: ReleaseOptions) -> None:
    """
    Args:
        commit: the commit that has the tag of the version on the server.
        version: that version.
        options: the files and the audited tree.

    Raises:
        RuntimeError: it is not here or not the audited one, or its changelog or
            its pyproject.toml names another version.
    """
    try:
        run(["cat-file", "-e", f"{commit}^{{commit}}"])
    except GitRunError as exc:
        raise RuntimeError(
            f"The commit that {version.to_tag()} marks on the server is not here yet. "
            "Run 'git fetch --tags' and repeat."
        ) from exc
    ensure_tree(commit, options.expect_tree)
    wrong = f"{version.to_tag()} marks the wrong commit on the server, {commit[:10]}"
    entry = newest_entry(_text_at(commit, options.changelog_path))
    if entry is None or entry[0] != version:
        raise RuntimeError(f"{wrong}: CHANGELOG.md does not name the version there.")
    try:
        _refuse_other_versions(commit, version, options, {})
    except RuntimeError as exc:
        raise RuntimeError(f"{wrong}: {exc}") from exc


def _create_tag(tag: str, text: str, commit: str, preview: bool) -> None:
    """
    Raises:
        RuntimeError: the tag is here already, on another commit.
    """
    if tag not in get_tags():
        tag_annotated(tag, text, commit, preview=preview)
    elif run(["rev-parse", f"refs/tags/{tag}^{{commit}}"]) != commit:
        raise RuntimeError(
            f"{tag} is here already, but on another commit than {commit}, and the "
            f"server does not have it. Delete it with 'git tag -d {tag}' and repeat."
        )


def finish_release(options: ReleaseOptions) -> None:
    """
    Args:
        options: the files, the audited tree and whether this is a preview; the
            version and its text come from the changelog.

    Raises:
        RuntimeError: nothing here is ready to be released, or no commit is the
            audited one, and nothing was pushed; or a server refused the push.
    """
    tags = _tags_of_server()
    changelog = _text_at("HEAD", options.changelog_path)
    entry = newest_entry(changelog)
    if entry is None:
        raise RuntimeError(f"CHANGELOG.md names no version. {PREPARE_FIRST}")
    _refuse_two_entries(changelog, tags)
    version, text = entry
    tag = version.to_tag()
    commit = _tagged_commit(tags, version)
    if commit is None:
        commit = _choose_commit(entry, options)
    else:
        _check_tagged(commit, version, options)

    print(f"Releasing {tag} on commit {commit}")
    newer = run(["rev-list", "--count", "--first-parent", f"{commit}..HEAD"])
    if newer != "0":
        print(
            f"[INFO] {newer} newer commit(s) are not part of {tag}: "
            f"git log --first-parent {commit[:10]}..HEAD"
        )
    _create_tag(tag, text, commit, options.preview)
    try:
        push_branch(".", [], sign=True, refs=(tag,), preview=options.preview)
    except RuntimeError as exc:
        raise RuntimeError(
            f"{exc}\nRepeat 'pkgmgr release --finish' when that is solved, it sends "
            f"the same {tag}. Once the next version is merged, a mirror that misses "
            f"this one gets it with 'git push <address of the mirror> {tag}'."
        ) from exc
    move_latest(tag, by_server=True, preview=options.preview)
