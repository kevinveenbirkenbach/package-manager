from __future__ import annotations

import argparse

from pkgmgr.cli.output.helptext import add_command, examples

from .common import SortedSubParsersAction


def _add_open_parser(branch_subparsers: argparse._SubParsersAction) -> None:
    branch_open = add_command(
        branch_subparsers,
        "open",
        "Create a branch on top of a base branch and push it. Has no dry run.",
        description=(
            "Fetch origin, check out the base branch, pull it, create the new "
            "branch and push it to origin as its upstream. Has no dry run."
        ),
    )
    branch_open.add_argument(
        "name",
        nargs="?",
        help="Name of the new branch. Without one the command asks for it.",
    )
    branch_open.add_argument(
        "--base",
        default="main",
        help=(
            "Branch the new one starts from; it must exist. Default: main, or "
            "master when there is no main."
        ),
    )


def _add_close_parser(branch_subparsers: argparse._SubParsersAction) -> None:
    branch_close = add_command(
        branch_subparsers,
        "close",
        "Merge a branch into the base branch, push the base and delete the "
        "branch here and on origin, after a question. Has no dry run.",
        description=(
            "Merge a branch into the base branch with a merge commit, push the "
            "base and delete the branch here and on origin. Asks first; has no "
            "dry run. Nothing is changed while origin has commits of the branch "
            "that are missing here, or when .github/repository.yml closes the "
            "base for every push."
        ),
    )
    branch_close.add_argument(
        "name",
        nargs="?",
        help="Branch to close. Default: the current one.",
    )
    branch_close.add_argument(
        "--base",
        default="main",
        help=(
            "Branch to merge into; it must exist. Default: main, or master when "
            "there is no main."
        ),
    )
    branch_close.add_argument(
        "-f",
        "--force",
        action="store_true",
        help="Close the branch without the question. Every check stays.",
    )


def _add_drop_parser(branch_subparsers: argparse._SubParsersAction) -> None:
    branch_drop = add_command(
        branch_subparsers,
        "drop",
        "Delete a branch here and on origin without merging it, after a "
        "question. Has no dry run.",
        description=(
            "Delete a branch here and on origin without merging it. Asks first "
            "and says how many commits are on no other branch or tag; has no dry "
            "run. Nothing is changed while the branch has commits that no remote, "
            "no other branch and no tag holds, or while origin has commits of it "
            "that are missing here."
        ),
    )
    branch_drop.add_argument(
        "name",
        nargs="?",
        help="Branch to drop. Default: the current one.",
    )
    branch_drop.add_argument(
        "--base",
        default="main",
        help=(
            "Branch that is never dropped, and that is checked out when the "
            "dropped one was current; it must exist. Default: main, or master "
            "when there is no main."
        ),
    )
    branch_drop.add_argument(
        "-f",
        "--force",
        action="store_true",
        help="Drop the branch without the question. Every check stays.",
    )


def _add_cleanup_parser(branch_subparsers: argparse._SubParsersAction) -> None:
    branch_cleanup = add_command(
        branch_subparsers,
        "cleanup",
        "Delete merged branches that no worktree holds, here and on the "
        "remotes. Only prints the plan until --apply.",
        description=(
            "Fetch every remote, then plan the merged branches that no worktree "
            "holds. With --apply they are deleted here and on the remotes, each "
            "after it was read again. The default branch, a protected one, one "
            "below archive/, a --merged-into REF and a branch that an open pull "
            "request comes from or goes into stay.\n\n"
            "Exit codes: 0 when nothing failed, items that were left out included, "
            "or when only the plan was printed; 1 when --apply failed on an item or "
            "could not read one; 2 when a repository was refused or a --branch "
            "matches nothing."
        ),
        epilog=examples(
            "pkgmgr branch cleanup",
            "pkgmgr branch cleanup --apply",
            "pkgmgr branch cleanup --all --json",
        ),
    )
    add_apply_options(branch_cleanup)
    branch_cleanup.add_argument(
        "--local",
        action="store_true",
        help=(
            "Delete only local branches, and only those whose tip is an ancestor "
            "of the remote-tracking default branch or of a --merged-into REF. "
            "Reads no forge token and runs no hook; never fetches, pushes or "
            "touches a remote branch, a worktree or docker. A repository in which "
            "git cannot tell what holds a branch is refused. The page "
            "docs/commands/branches/branch.md lists every rule."
        ),
    )
    add_scan_options(branch_cleanup)
    add_min_age_option(branch_cleanup)


def _add_purge_parser(branch_subparsers: argparse._SubParsersAction) -> None:
    branch_purge = add_command(
        branch_subparsers,
        "purge",
        "Delete unmerged or dirty branches with their worktrees, here and on "
        "the remotes, after a question per item that names what is lost.",
        description=(
            "Delete unmerged or dirty branches with their worktrees, here and on "
            "the remotes. Every item has its own question, which names what is "
            "lost: commits, changed files, ignored files that look like a secret "
            "and the volumes of a stopped compose stack. Without a yes the item "
            "stays. Has no dry run."
        ),
        epilog=examples("pkgmgr branch purge --branch feature/old"),
    )
    add_scan_options(branch_purge)
    add_min_age_option(branch_purge)


def _add_tree_parser(branch_subparsers: argparse._SubParsersAction) -> None:
    branch_tree = add_command(
        branch_subparsers,
        "tree",
        "Print the branches and worktrees of every managed repository with "
        "their cleanup state. Fetches nothing.",
    )
    branch_tree.add_argument(
        "--format",
        choices=("json", "yaml"),
        default="json",
        help="Output format. Default: json.",
    )
    branch_tree.add_argument(
        "--output",
        metavar="FILE",
        help="Replace FILE in one step instead of printing.",
    )


def add_branch_subparsers(
    subparsers: argparse._SubParsersAction,
) -> None:
    """
    Register branch command and its subcommands.
    """
    branch_parser = add_command(
        subparsers,
        "branch",
        "Create, merge and delete branches of the current repository, here and "
        "on the remotes: open, close, drop, cleanup, purge, tree.",
        description=(
            "Create, merge and delete branches of the repository that holds the "
            "current directory, here and on its remotes. close, drop and purge "
            "ask before they delete, cleanup only prints its plan until --apply, "
            "and tree only reads. cleanup and purge take --all for every managed "
            "repository; tree always reads all of them."
        ),
    )
    branch_subparsers = branch_parser.add_subparsers(
        dest="subcommand",
        title="subcommands",
        metavar="<subcommand>",
        required=True,
        action=SortedSubParsersAction,
    )
    _add_open_parser(branch_subparsers)
    _add_close_parser(branch_subparsers)
    _add_drop_parser(branch_subparsers)
    _add_cleanup_parser(branch_subparsers)
    _add_purge_parser(branch_subparsers)
    _add_tree_parser(branch_subparsers)


def add_apply_options(sub: argparse.ArgumentParser) -> None:
    sub.add_argument(
        "--apply",
        action="store_true",
        help="Execute the plan instead of only printing it",
    )
    sub.add_argument(
        "--json",
        action="store_true",
        help="Print the plan as JSON",
    )


def add_scan_options(sub: argparse.ArgumentParser) -> None:
    sub.add_argument(
        "--all",
        action="store_true",
        help="Scan every pkgmgr-managed repository instead of the current one",
    )
    sub.add_argument(
        "--branch",
        action="append",
        default=[],
        metavar="NAME",
        help="Only this branch (or worktree path); repeatable",
    )
    sub.add_argument(
        "--exclude",
        action="append",
        default=[],
        metavar="NAME",
        help="Skip this branch (or worktree path); repeatable",
    )
    sub.add_argument(
        "--merged-into",
        action="append",
        default=[],
        metavar="REF",
        help=(
            "Also count an item as merged when its commits are in REF (an "
            "integration line); REF is protected and a checkout at its tip "
            "counts as fresh; repeatable"
        ),
    )
    sub.add_argument(
        "--sizes",
        action="store_true",
        help="Measure each worktree's disk usage (du) into the plan",
    )


def add_min_age_option(sub: argparse.ArgumentParser) -> None:
    sub.add_argument(
        "--min-age",
        type=float,
        metavar="HOURS",
        help="Skip items whose newest commit, worktree index or changed file is younger",
    )
