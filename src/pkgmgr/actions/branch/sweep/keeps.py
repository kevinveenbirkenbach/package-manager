from __future__ import annotations

from collections.abc import Callable

from pkgmgr.core.git.errors import GitRunError
from pkgmgr.core.git.run import CONFIG_VIEWS

from ..held import _git_dirs
from .model import DELETE_MERGED_KEY, Item, Repo
from .probes import _config_read


def _opted_out(repo_root: str) -> set[str]:
    """
    Find the branches whose `branch.<name>.deleteMerged` is false.

    Args:
        repo_root: main worktree root of the repository.

    Returns:
        Each branch that `git --git-dir=<dir> config` sets false in, for each
        of _git_dirs (so also config.worktree and includeIf onbranch) in each
        of CONFIG_VIEWS, so the union of what the caller's config variables
        and the default system and global config give.

    Raises:
        GitBaseError: when git cannot read one of these configs.
    """
    names: set[str] = set()
    for git_dir in _git_dirs(repo_root):
        for view in CONFIG_VIEWS:
            try:
                out = _config_read(
                    [
                        f"--git-dir={git_dir}",
                        "config",
                        "--null",
                        "--type=bool",
                        "--get-regexp",
                        DELETE_MERGED_KEY,
                    ],
                    repo_root,
                    view,
                )
            except GitRunError as exc:
                if exc.returncode == 1:
                    continue
                raise
            for record in out.split("\0"):
                key, _, value = record.partition("\n")
                if value == "false":
                    names.add(key.removeprefix("branch.").removesuffix(".deletemerged"))
    return names


def _local_upstreams(repo_root: str) -> set[tuple[str, str]]:
    """
    Read each local branch's upstream as git resolves it in any worktree.

    Args:
        repo_root: main worktree root of the repository.

    Returns:
        (branch, upstream branch) for each `%(upstream)` under `refs/heads/`
        that `git --git-dir=<dir> for-each-ref` gives for any of _git_dirs in
        any of CONFIG_VIEWS.
    """
    pairs: set[tuple[str, str]] = set()
    for git_dir in _git_dirs(repo_root):
        for view in CONFIG_VIEWS:
            out = _config_read(
                [
                    f"--git-dir={git_dir}",
                    "for-each-ref",
                    "--format=%(refname)%00%(upstream)",
                    "refs/heads",
                ],
                repo_root,
                view,
            )
            for line in out.splitlines():
                ref, _, upstream = line.partition("\0")
                if upstream.startswith("refs/heads/"):
                    pairs.add(
                        (
                            ref.removeprefix("refs/heads/"),
                            upstream.removeprefix("refs/heads/"),
                        )
                    )
    return pairs


def _keep_by_config(repo: Repo, chosen: Callable[[Item], bool]) -> None:
    """
    Keep, as `git branch --delete-merged` does, each branch whose
    `branch.<name>.deleteMerged` is false and each local upstream of a branch
    that stays, also of one kept so or one the filters leave out.

    Args:
        repo: a repository planned with scope `local`; each kept item that
            would be deleted loses its actions and gets the reason as its skip.
        chosen: the --branch and --exclude filter; only an eligible chosen
            item is deleted, every other branch stays.
    """
    pending = {
        item.branch: item for item in repo.items if item.eligible and chosen(item)
    }
    for name, reason in _config_keeps(
        repo.opted_out, repo.upstreams, set(pending)
    ).items():
        item = pending[name]
        item.actions = []
        item.skip = item.skip or reason


def _config_keeps(
    opted_out: set[str], upstreams: set[tuple[str, str]], pending: set[str]
) -> dict[str, str]:
    """
    Args:
        opted_out: branches whose `branch.<name>.deleteMerged` is false.
        upstreams: (branch, local upstream branch) pairs.
        pending: the branches that would be deleted; every other stays.

    Returns:
        Pending branch -> keep reason, for each one opted out or the local
        upstream of a branch that stays, also of one kept so.
    """
    reasons = {name: f"kept: branch.{name}.deleteMerged is false" for name in opted_out}
    leaving = set(pending)
    while True:
        for child, parent in sorted(upstreams):
            if child not in leaving:
                reasons.setdefault(parent, f"kept: local upstream of {child}")
        kept = reasons.keys() & leaving
        if not kept:
            return {name: reasons[name] for name in pending - leaving}
        leaving -= kept
