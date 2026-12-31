from __future__ import annotations

import os
import shlex

from pkgmgr.core.git.commands import (
    GitDeleteRemoteBranchError,
    delete_remote_branch,
)
from pkgmgr.core.git.errors import GitRunError
from pkgmgr.core.git.queries import (
    get_current_branch,
    list_remotes,
    resolve_base_branch,
)
from pkgmgr.core.git.run import run
from pkgmgr.core.text import visible

from .held import _common_dir, _held_branches
from .sweep.probes import _git

DETACHED = "HEAD"


def feature_branch(name: str | None, base: str, cwd: str) -> tuple[str, str]:
    """
    Args:
        name: the branch as given, or None for the one checked out.
        base: the base branch that was asked for; master counts as main where
            there is no main.
        cwd: any directory inside the repository.

    Returns:
        The branch and the base branch.

    Raises:
        RuntimeError: no branch is given or checked out, or it is the base.
    """
    branch = name or get_current_branch(cwd=cwd)
    if not branch or branch == DETACHED:
        raise RuntimeError("No branch is checked out here. Name the branch.")
    base = resolve_base_branch(base, cwd=cwd)
    if branch == base:
        raise RuntimeError(
            f"{base!r} is the base branch and is never deleted. Name another branch."
        )
    return branch, base


def local_tip(branch: str, cwd: str) -> str:
    """
    Args:
        branch: a branch name, never read as a tag or commit.
        cwd: any directory inside the repository.

    Returns:
        Its commit.

    Raises:
        RuntimeError: there is no such local branch.
    """
    try:
        return run(
            ["rev-parse", "--verify", "--quiet", f"refs/heads/{branch}^{{commit}}"],
            cwd=cwd,
        )
    except GitRunError as exc:
        raise RuntimeError(f"There is no local branch {branch!r}.") from exc


def require_tip(branch: str, tip: str, cwd: str) -> None:
    """
    Args:
        branch: a branch about to be deleted.
        tip: its commit when everything was checked.
        cwd: any directory inside the repository.

    Raises:
        RuntimeError: it has another commit now, which nobody checked.
    """
    if local_tip(branch, cwd) != tip:
        raise RuntimeError(
            f"Branch {branch!r} got new commits meanwhile, so it was not deleted. "
            "Run the command again."
        )


def require_pushed(base: str, tip: str, cwd: str) -> None:
    """
    Args:
        base: the branch that is pushed after tip is merged into it.
        tip: the commit to merge.
        cwd: any directory inside the repository.

    Raises:
        RuntimeError: that push would also send commits nobody asked about. The
            merge of tip that an earlier try left is none of them.
        GitRunError: origin cannot be read, or lacks the branch.
    """
    run(["fetch", "origin", f"refs/heads/{base}"], cwd=cwd)
    known = ["--not", "FETCH_HEAD", tip]
    found = run(["rev-list", "--parents", f"refs/heads/{base}", *known], cwd=cwd)
    others = [line for line in found.splitlines() if tip not in line.split()[2:]]
    if others:
        raise RuntimeError(
            f"Your local {base!r} has commits that origin does not have "
            f"({len(others)}), and closing would push them too, so nothing was "
            "changed. Push them or move them to a branch of their own first."
        )


def require_merged(branch: str, tip: str, base: str, cwd: str) -> None:
    """
    Args:
        branch: a branch about to be deleted.
        tip: its commit.
        base: the branch it was merged into.
        cwd: any directory inside the repository.

    Raises:
        RuntimeError: the base does not have the commit.
    """
    try:
        run(["merge-base", "--is-ancestor", tip, f"refs/heads/{base}"], cwd=cwd)
    except GitRunError as exc:
        raise RuntimeError(
            f"git merged without an error, but {base!r} does not have the commits of "
            f"{branch!r}, so nothing was pushed or deleted. A setting such as "
            f"branch.{visible(base)}.mergeOptions does that. 'git status' shows what "
            "the merge left."
        ) from exc


def _drop_config(branch: str, cwd: str) -> str | None:
    """
    Args:
        branch: the deleted branch; a missing section is no error.
        cwd: any directory inside the repository.

    Returns:
        None, or a note why the section was kept, e.g. a locked config.
    """
    config = os.path.join(_common_dir(cwd), "config")
    try:
        _git(["config", "--file", config, "--remove-section", f"branch.{branch}"], cwd)
    except GitRunError as exc:
        stderr = (exc.stderr or "").strip()
        if "no such section" in stderr.lower():
            return None
        return f"config branch.{branch} kept: {(stderr or str(exc)).splitlines()[0]}"
    return None


def delete_at(branch: str, tip: str, cwd: str) -> str | None:
    """
    Args:
        branch: the local branch to delete.
        tip: the only commit at which git may delete it.
        cwd: any directory inside the repository.

    Returns:
        None, or a note why the section of the branch in the config was kept.

    Raises:
        RuntimeError: a worktree has the branch checked out, rebases or bisects
            it, a symbolic ref points at it, or it has another commit now.
        GitRunError: git could not delete it.
    """
    held = _held_branches(cwd).get(branch)
    if held:
        raise RuntimeError(f"branch {branch} is held: {held}")
    try:
        _git(["update-ref", "--no-deref", "-d", f"refs/heads/{branch}", tip], cwd)
    except GitRunError:
        require_tip(branch, tip, cwd)
        raise
    return _drop_config(branch, cwd)


def delete_both(branch: str, tip: str, remote: str | None, done: str, cwd: str) -> None:
    """
    Args:
        branch: the branch to delete, first here and then on origin.
        tip: its commit here.
        remote: its commit on origin, None when it is not there.
        done: what happened to it here, for the error.
        cwd: any directory inside the repository.

    Raises:
        RuntimeError: as delete_at raises it, or origin kept its branch.
    """
    note = delete_at(branch, tip, cwd)
    if note:
        print(f"[WARN] {visible(note)}")
    if remote is None:
        return
    try:
        delete_remote_branch("origin", branch, remote, cwd=cwd)
    except GitDeleteRemoteBranchError as exc:
        raise RuntimeError(f"Branch {branch!r} is {done} here. {exc}") from exc


def _on_origin(branch: str, cwd: str) -> str | None:
    if "origin" not in list_remotes(cwd=cwd):
        return None
    ref = f"refs/heads/{branch}"
    listed = run(["ls-remote", "origin", ref], cwd=cwd).splitlines()
    commits = {name: commit for commit, _, name in (x.partition("\t") for x in listed)}
    return commits.get(ref)


def origin_tip(branch: str, tip: str, cwd: str) -> str | None:
    """
    Args:
        branch: a branch name.
        tip: its local commit.
        cwd: any directory inside the repository.

    Returns:
        Its commit on origin as it is now, not as the last fetch left it, or None
        when origin or the branch is missing.

    Raises:
        RuntimeError: origin has commits of the branch that tip lacks.
        GitRunError: origin cannot be read.
    """
    remote = _on_origin(branch, cwd)
    if remote is None:
        return None
    try:
        run(["merge-base", "--is-ancestor", remote, tip], cwd=cwd)
    except GitRunError as exc:
        raise RuntimeError(
            f"origin/{visible(branch)} has commits that your local branch {branch!r} "
            "does not have, so nothing was changed. Run 'git pull' on "
            f"{branch!r} and try again."
        ) from exc
    return remote


def _is_out(branch: str, cwd: str) -> bool:
    """
    Args:
        branch: a local branch.
        cwd: any directory inside the repository.

    Returns:
        Whether a push address of origin has the commit of the branch as its tip.
        One that cannot be read counts as one that has not.
    """
    ref, tip = f"refs/heads/{branch}", local_tip(branch, cwd)
    urls = run(["remote", "get-url", "--push", "--all", "origin"], cwd=cwd)
    for url in urls.splitlines():
        try:
            listed = run(["ls-remote", "--", url, ref], cwd=cwd)
        except GitRunError:
            continue
        if f"{tip}\t{ref}" in listed.splitlines():
            return True
    return False


def after_refused_push(branch: str, base: str, before: str, cwd: str) -> str:
    """
    Args:
        branch: the branch that was merged into the base here.
        base: the base, whose push a server has refused.
        before: the commit that the base had on origin before.
        cwd: any directory inside the repository.

    Returns:
        What that leaves, with the commands that take the merge back unless a server
        has it. They stop when something is staged, because git would drop it
        without a word.
    """
    left = f"Branch {branch!r} stays, nothing was deleted."
    if _is_out(base, cwd):
        return (
            f"{left} A push address of origin has the merge already, so it stays in "
            f"your local {base!r} too. Solve what stopped the push, then close the "
            "branch again."
        )
    here = f"git -C {shlex.quote(os.path.abspath(cwd))}"
    return (
        f"{left} Your local {base!r} still has the merge. To bring the branch there "
        "through a pull request instead, take it back:\n"
        f"  {here} switch {shlex.quote(visible(base))} &&\n"
        f"  {here} diff --cached --stat --exit-code &&\n"
        f"  {here} reset --keep {before}"
    )


def only_here(branch: str, tip: str, pushed: str | None, cwd: str) -> int:
    """
    Args:
        branch: a branch name.
        tip: its local commit.
        pushed: a commit whose history does not count, or None.
        cwd: any directory inside the repository.

    Returns:
        How many commits of tip no other branch, no tag and not pushed holds.
    """
    return int(
        run(
            [
                "rev-list",
                "--count",
                tip,
                "--not",
                *filter(None, [pushed]),
                f"--exclude={branch}",
                "--branches",
                f"--exclude=origin/{branch}",
                "--remotes",
                "--tags",
            ],
            cwd=cwd,
        )
    )
