from __future__ import annotations

import argparse

from pkgmgr.actions.gc.risk.levels import LEVELS

from .branch_cmd import add_apply_options, add_min_age_option, add_scan_options


def add_gc_subparser(subparsers: argparse._SubParsersAction) -> None:
    gc = subparsers.add_parser(
        "gc",
        help=(
            "Garbage-collect the current repository, or every one with --all: "
            "worktree cleanup and branch cleanup in one pass (dry-run unless "
            "--apply or, with --risk, --pick)"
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
            "Plan branches, worktrees, docker volumes, unused images, idle build "
            "cache, stopped containers, /tmp entries, codebase-memory-mcp graphs "
            "whose root is missing or no git repository, orphaned compose projects, "
            "git object stores and .state clones, nix garbage and generations, "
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
            "With --risk: JSON object of /tmp path -> owner task status; only "
            "an entry whose task is done or stopped and that is unchanged for "
            "24 h is low"
        ),
    )
