from __future__ import annotations

import argparse

from pkgmgr.cli.output.helptext import add_command, examples

from .branch_cmd import add_apply_options, add_min_age_option, add_scan_options
from .common import SortedSubParsersAction


def _add_flow_options(parser: argparse.ArgumentParser, default: str) -> None:
    parser.add_argument(
        "--pull",
        action="append",
        metavar="REF",
        help=(
            "Ref merged into the branch before a gate, deploy or merge; "
            f"repeatable, kept in order ({default})"
        ),
    )
    parser.add_argument(
        "--push",
        action="append",
        metavar="BRANCH",
        help=(
            "Branch the branch is merged into when finished, then pushed by "
            f"the operator; repeatable, kept in order ({default})"
        ),
    )


def _add_flow_parser(worktree_subparsers: argparse._SubParsersAction) -> None:
    flow = add_command(
        worktree_subparsers,
        "flow",
        "Show the merge flow of a worktree; set replaces it, clear removes it. "
        "Has no dry run.",
        description=(
            "The merge flow lists the refs that are merged into the branch of a "
            "worktree (pull) and the branches it is merged into (push). Without set "
            "or clear the command only shows it. It is kept in pkgmgr/flow.yml "
            "inside the git directory of the worktree. Has no dry run."
        ),
        epilog=examples(
            "pkgmgr worktree flow",
            "pkgmgr worktree flow set --pull origin/main --push main",
            "pkgmgr worktree flow clear",
        ),
    )
    flow.add_argument(
        "target",
        nargs="?",
        metavar="set|clear|PATH",
        help="`set` or `clear`, else the worktree to show (default: .)",
    )
    flow.add_argument(
        "path",
        nargs="?",
        metavar="PATH",
        help="Worktree of set or clear (default: .)",
    )
    _add_flow_options(flow, "set only, replaces the list")
    flow.add_argument(
        "--no-pull", action="store_true", help="set only: an empty pull list"
    )
    flow.add_argument(
        "--no-push", action="store_true", help="set only: an empty push list"
    )
    flow.add_argument("--json", action="store_true", help="Print the flow as JSON")


def _add_up_parser(worktree_subparsers: argparse._SubParsersAction) -> None:
    up = add_command(
        worktree_subparsers,
        "up",
        "Check a branch out as a worktree in a fixed place and run its pinned "
        "setup hook. Has no dry run.",
        description=(
            "Check a branch out under <directories.worktrees>/<host>/<owner>/"
            "<repo>/<branch>, assign a slot, record the merge flow and run the "
            "worktree-init hook that the pkgmgr config pins for the repository. "
            "Has no dry run."
        ),
        epilog=examples(
            "pkgmgr worktree up feature/x",
            "pkgmgr worktree up feature/x --base origin/main",
        ),
    )
    up.add_argument("name", help="Branch to check out; created when it exists nowhere")
    up.add_argument(
        "--base",
        metavar="REF",
        help="Start point of a new branch (origin's default branch when omitted)",
    )
    up.add_argument(
        "--path",
        metavar="DIR",
        help=(
            "Exact checkout path instead of the standard one, e.g. a directory "
            "an agent sandbox releases"
        ),
    )
    _add_flow_options(up, "default: the base, for push its local branch")
    up.add_argument("--json", action="store_true", help="Print the result as JSON")


def _add_orphans_parser(worktree_subparsers: argparse._SubParsersAction) -> None:
    orphans = add_command(
        worktree_subparsers,
        "orphans",
        "List merged and abandoned branches and worktrees with a proposal each. "
        "Fetches, but changes no branch or worktree.",
        epilog=examples("pkgmgr worktree orphans --stale-days 30 --top 10"),
    )
    add_scan_options(orphans)
    orphans.add_argument(
        "--stale-days",
        type=int,
        required=True,
        metavar="DAYS",
        help=(
            "Unmerged work counts as stale-open when it is idle for longer and has "
            "changed files, commits that were not pushed or no remote branch"
        ),
    )
    orphans.add_argument(
        "--top",
        type=int,
        required=True,
        metavar="N",
        help="Rows per class in the text table; 0 prints the counts only",
    )
    orphans.add_argument("--json", action="store_true", help="Print every row as JSON")


def _add_cleanup_parser(worktree_subparsers: argparse._SubParsersAction) -> None:
    cleanup = add_command(
        worktree_subparsers,
        "cleanup",
        "Remove clean worktrees whose commits are merged or pushed; the branches "
        "stay. Only prints the plan until --apply.",
        description=(
            "Plan the clean worktrees whose commits are merged or pushed. With "
            "--apply each one goes after it was read again: the pinned "
            "worktree-fini hook runs, then the stopped compose stack with the "
            "images that nothing else uses and the checkout are removed, and the "
            "volumes only when the branch is merged. "
            "The branch stays. A worktree with a running stack, an ignored secret "
            "or another checkout inside is kept, and the plan says why. When a "
            "compose stack was removed, dangling docker images and unused build "
            "cache of the whole host go too."
        ),
        epilog=examples("pkgmgr worktree cleanup", "pkgmgr worktree cleanup --apply"),
    )
    add_apply_options(cleanup)
    add_scan_options(cleanup)
    add_min_age_option(cleanup)


def add_worktree_subparsers(subparsers: argparse._SubParsersAction) -> None:
    worktree_parser = add_command(
        subparsers,
        "worktree",
        "Create worktrees, record how they are merged, remove finished ones and "
        "list abandoned ones: up, flow, cleanup, orphans.",
        description=(
            "Create git worktrees in a fixed place, record how each one is merged, "
            "remove the finished ones and list the abandoned ones. cleanup only "
            "prints its plan until --apply."
        ),
    )
    worktree_subparsers = worktree_parser.add_subparsers(
        dest="subcommand",
        title="subcommands",
        metavar="<subcommand>",
        required=True,
        action=SortedSubParsersAction,
    )
    _add_up_parser(worktree_subparsers)
    _add_flow_parser(worktree_subparsers)
    _add_cleanup_parser(worktree_subparsers)
    _add_orphans_parser(worktree_subparsers)
