from __future__ import annotations

import argparse

from pkgmgr.actions.gc.risk.levels import LEVELS
from pkgmgr.cli.output.helptext import add_command, examples

from .branch_cmd import add_apply_options, add_min_age_option, add_scan_options


def add_gc_subparser(subparsers: argparse._SubParsersAction) -> None:
    gc = add_command(
        subparsers,
        "gc",
        "Remove finished worktrees and merged branches in one pass. Only prints "
        "the plan until --apply.",
        description=(
            "Run `worktree cleanup` and `branch cleanup` in one pass, for the "
            "current repository or with --all for every managed one. Nothing is "
            "removed until --apply; only --risk with --pick acts at once. When a "
            "compose stack was removed, dangling docker images and unused build "
            "cache of the whole host go too.\n\n"
            "--report only prints what uses the disk. --risk plans more kinds of "
            "items and gives each a risk class."
        ),
        epilog=examples(
            "pkgmgr gc",
            "pkgmgr gc --apply",
            "pkgmgr gc --report --docker",
            "pkgmgr gc --risk low",
        ),
    )
    add_apply_options(gc)
    add_scan_options(gc)
    add_min_age_option(gc)
    _add_report_options(gc)
    _add_risk_options(gc)


def _add_report_options(gc: argparse.ArgumentParser) -> None:
    gc.add_argument(
        "--report",
        action="store_true",
        help=(
            "Print a read-only disk inventory instead of the cleanup plan: "
            "worktrees, preserved changes, --root children, core dumps, "
            "docker usage and free space per filesystem"
        ),
    )
    gc.add_argument(
        "--root",
        action="append",
        default=[],
        metavar="DIR",
        help="With --report: also measure the direct children of DIR; repeatable",
    )
    gc.add_argument(
        "--threshold-mb",
        type=int,
        default=0,
        metavar="MB",
        help="With --report: list only --root children larger than MB (0: all)",
    )
    gc.add_argument(
        "--docker",
        action="store_true",
        help="With --report: also read `docker system df`",
    )


def _add_risk_options(gc: argparse.ArgumentParser) -> None:
    gc.add_argument(
        "--risk",
        choices=LEVELS,
        help=(
            "Plan branches, worktrees, docker volumes, unused images, unused build "
            "cache, stopped containers, entries of the temporary directory "
            "($TMPDIR, else /tmp), codebase-memory-mcp graphs "
            "whose root is missing or no git repository, orphaned compose projects, "
            "git object stores, clones in .state and .worktrees, nix garbage and "
            "generations, "
            "build output a .gitignore pattern ignores (paths with a known "
            "secret or tool state name kept), "
            "prunable worktree "
            "registrations and stale remote refs with a risk class each and "
            "print the items up to RISK; --apply removes exactly the low items "
            "of that plan and needs --risk low; with --branch only the matching "
            "git items are planned"
        ),
    )
    gc.add_argument(
        "--pick",
        action="append",
        default=[],
        metavar="KIND:NAME",
        help=(
            "With --risk: remove exactly this low or medium plan item at once, "
            "also without --apply, after its own re-check; repeatable; "
            "worktree, image, build-cache, "
            "container and tmp items delete only as low and branch, stale and "
            "volume items never, so a medium pick of those ends skipped; only "
            "compose, nix, ignored, registration and remote-ref items act on a "
            "medium pick; object stores and clones are always high; a high "
            "item is refused "
            "(exit 2) and a key not in the plan fails the run (exit 1), both "
            "before anything is removed"
        ),
    )
    gc.add_argument(
        "--owners",
        metavar="FILE",
        help=(
            "With --risk: JSON object of path in the temporary directory -> owner "
            "task status; only an entry whose task is done or stopped and that is "
            "unchanged for 24 h is low"
        ),
    )
