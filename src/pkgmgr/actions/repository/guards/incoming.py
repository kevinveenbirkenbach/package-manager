from __future__ import annotations

from contextlib import suppress
from itertools import islice
from pathlib import Path

from pkgmgr.core.git import GitRunError, run
from pkgmgr.core.git.queries import (
    get_config_value,
    get_current_branch,
    get_head_commit,
    get_upstream_ref,
)

NO_REBASE = ("false", "no", "off", "0")
FETCH_VALUE_OPTIONS = {
    "--deepen",
    "--depth",
    "--negotiation-include",
    "--negotiation-restrict",
    "--negotiation-tip",
    "--refmap",
    "--server-option",
    "--shallow-exclude",
    "--shallow-since",
    "--upload-pack",
    "-o",
}
FETCH_OPTIONS = FETCH_VALUE_OPTIONS | {
    "--all",
    "--append",
    "--force",
    "--ipv4",
    "--ipv6",
    "--jobs",
    "--keep",
    "--prune",
    "--set-upstream",
    "--show-forced-updates",
    "--tags",
    "--unshallow",
    "--update-shallow",
    "-4",
    "-6",
    "-a",
    "-f",
    "-j",
    "-k",
    "-p",
    "-t",
}
VALUE_OPTIONS = FETCH_VALUE_OPTIONS | {
    "--cleanup",
    "--strategy",
    "--strategy-option",
    "-X",
    "-s",
}


def split_pull_args(args: list[str]) -> tuple[list[str], list[str]]:
    """
    Args:
        args: The arguments of a `git pull`.

    Returns:
        Those for its fetch, with the remote and the refspecs, and those for its
        merge or rebase.
    """
    fetch: list[str] = []
    merge: list[str] = []
    words = iter(args)
    for word in words:
        if word == "--":
            fetch += [word, *words]
            break
        name = word.partition("=")[0] if word.startswith("--") else word[:2]
        fetches = name.replace("--no-", "--") in FETCH_OPTIONS
        part = fetch if fetches or not word.startswith("-") else merge
        part.append(word)
        if word in VALUE_OPTIONS:
            part += islice(words, 1)
    return fetch, merge


def _fetch_head(repo_dir: str) -> Path:
    path = run(["rev-parse", "--git-path", "FETCH_HEAD"], cwd=repo_dir)
    return Path(repo_dir, path)


def forget_fetched(repo_dir: str) -> None:
    """
    Args:
        repo_dir: Directory of the checkout. A `git pull` that appends to what it
            fetched before finds nothing there any more.
    """
    _fetch_head(repo_dir).write_text("", encoding="utf-8")


def fetch_incoming(repo_dir: str, fetch_args: list[str]) -> list[str]:
    """
    Args:
        repo_dir: Directory of the checkout.
        fetch_args: Arguments for `git fetch`.

    Returns:
        The full hashes of the fetched commits a `git pull` would merge.

    Raises:
        GitBaseError: The fetch failed or brought nothing for this branch, or it
            moved the branch itself, which is back where it was then.
    """
    head = get_head_commit(cwd=repo_dir)
    try:
        run(["fetch", *fetch_args], cwd=repo_dir)
    finally:
        moved = get_head_commit(cwd=repo_dir) != head
        if moved:
            run(["update-ref", "HEAD", head or ""], cwd=repo_dir)
    if moved:
        raise GitRunError(
            f"The arguments let the fetch move the branch checked out in '{repo_dir}'. "
            "It is back where it was. Leave out --update-head-ok."
        )
    text = _fetch_head(repo_dir).read_text(encoding="utf-8", errors="replace")
    entries = [line.split("\t") for line in text.split("\n")]
    tips = [entry[0] for entry in entries if entry[1:2] == [""]]
    if not tips:
        raise GitRunError(
            "The fetch brought no commit for the branch checked out in "
            f"'{repo_dir}'. Check out a branch that tracks one on the remote, or "
            "set it with 'git branch --set-upstream-to=<remote>/<branch>'."
        )
    return run(["rev-parse", *(f"{tip}^0" for tip in tips)], cwd=repo_dir).split()


def _rebases(repo_dir: str, merge_args: list[str]) -> bool:
    asked = [w for w in merge_args if w.startswith(("-r", "--rebase", "--no-rebase"))]
    if asked:
        name, _, value = asked[-1].partition("=")
        return name != "--no-rebase" and value not in NO_REBASE
    keys = f"branch.{get_current_branch(repo_dir)}.rebase", "pull.rebase"
    settings = (get_config_value(key, cwd=repo_dir) for key in keys)
    return next(filter(None, settings), "false").lower() not in NO_REBASE


def _fork_points(repo_dir: str, tip: str) -> list[str]:
    """
    Args:
        repo_dir: Directory of the checkout.
        tip: The newest fetched commit.

    Returns:
        The commit of the upstream, also a former one, on which HEAD was built.
        When the upstream does not point at the fetched commit, one for
        every remote-tracking branch that does.
    """
    listed = ["for-each-ref", f"--points-at={tip}", "--format=%(refname)"]
    refs = run([*listed, "refs/remotes"], cwd=repo_dir).splitlines()
    upstream = f"refs/remotes/{get_upstream_ref(cwd=repo_dir)}"
    found = []
    for ref in [upstream] if upstream in refs else refs:
        with suppress(GitRunError):
            found.append(run(["merge-base", "--fork-point", ref, "HEAD"], cwd=repo_dir))
    return found


def refuse_dropped(repo_dir: str, merge_args: list[str], commit: str, tip: str) -> None:
    """
    Args:
        repo_dir: Directory of the checkout, already fetched.
        merge_args: Arguments for the merge or rebase of the `git pull`.
        commit: The full hash of the commit that comes in.
        tip: That of the newest fetched one, at which the remote-tracking
            branch points.

    Raises:
        GitRunError: The pull rebases, and would bring back commits that the
            server had once and dropped. A plain `git pull` leaves those out by
            itself, but not one that names the commit it pulls.
    """
    if not _rebases(repo_dir, merge_args):
        return
    listed = ["rev-list", "--cherry-pick", "--right-only", "--no-merges"]
    for fork in _fork_points(repo_dir, tip):
        dropped = run([*listed, f"{commit}...{fork}"], cwd=repo_dir).split()
        if dropped:
            raise GitRunError(
                f"The server dropped {len(dropped)} commit(s) that the branch in "
                f"'{repo_dir}' still has: {' '.join(sha[:10] for sha in dropped)}. "
                "Nothing was rebased, because that would bring them back. To keep "
                "only your own commits, run there:\n"
                f"  git rebase --onto {commit} {fork}\n"
                f"To keep the dropped ones as well:\n  git rebase {commit}"
            )
