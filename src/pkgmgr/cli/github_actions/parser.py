from __future__ import annotations

import argparse


def _add_pending(actions_subparsers: argparse._SubParsersAction) -> None:
    pending = actions_subparsers.add_parser(
        "pending",
        help="List workflow runs in status action_required.",
        description=(
            "List every workflow run in status action_required across the "
            "given repositories, or across all non-archived repositories of "
            "the given owners that your gh login can see. Without --owner and "
            "--repos, the owners of the github.com repositories in the pkgmgr "
            "config are used."
        ),
    )
    pending.add_argument(
        "--owner",
        nargs="+",
        default=[],
        metavar="OWNER",
        help="User or organization whose non-archived repositories to scan.",
    )
    pending.add_argument(
        "--repos",
        nargs="+",
        default=[],
        metavar="OWNER/REPO",
        help="Repositories to scan.",
    )
    pending.add_argument("--json", action="store_true", help="Print the runs as JSON.")


def _add_approve(actions_subparsers: argparse._SubParsersAction) -> None:
    approve = actions_subparsers.add_parser(
        "approve",
        help="Approve one workflow run in status action_required.",
        description=(
            "Fetch the run, refuse unless it is in status action_required, "
            "show what gets approved, ask y/N on a TTY (or take --yes) and "
            "approve it."
        ),
    )
    approve.add_argument("repo", metavar="OWNER/REPO", help="Repository of the run.")
    approve.add_argument("run_id", metavar="RUN_ID", help="Workflow run id.")
    approve.add_argument(
        "--yes",
        action="store_true",
        help="Approve without asking; required without a TTY.",
    )


def add_actions_subparsers(subparsers: argparse._SubParsersAction) -> None:
    """
    Args:
        subparsers: the top-level subparsers that receive ``actions``.
    """
    actions_parser = subparsers.add_parser(
        "actions",
        help="List and approve GitHub workflow runs that wait for a maintainer.",
        description=(
            "Workflow runs in status action_required (fork PRs, bot PRs) wait "
            "until a maintainer approves them. Uses the gh CLI and its login."
        ),
    )
    actions_subparsers = actions_parser.add_subparsers(
        dest="subcommand",
        help="Actions subcommands",
        required=True,
    )
    _add_pending(actions_subparsers)
    _add_approve(actions_subparsers)
