from __future__ import annotations

import argparse

from pkgmgr.cli.output.helptext import ExamplesHelpFormatter, examples


def _add_pending(actions_subparsers: argparse._SubParsersAction) -> None:
    """
    Args:
        actions_subparsers: the subparsers of ``actions`` that get
            ``pending``.
    """
    pending = actions_subparsers.add_parser(
        "pending",
        help="List the workflow runs that wait for approval. Reads only.",
        description=(
            "List every workflow run in status action_required across the "
            "given repositories, or across all non-archived repositories of "
            "the given owners that your gh login can see. Without --owner and "
            "--repos, the owners of the github.com repositories in the pkgmgr "
            "config are used."
        ),
        epilog=examples(
            "pkgmgr actions pending",
            "pkgmgr actions pending --owner alice --json",
            "pkgmgr actions pending --repos alice/mytool",
        ),
        formatter_class=ExamplesHelpFormatter,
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
    """
    Args:
        actions_subparsers: the subparsers of ``actions`` that get
            ``approve``.
    """
    approve = actions_subparsers.add_parser(
        "approve",
        help=(
            "Approve one waiting workflow run on GitHub, so that it starts; "
            "asks first unless --yes."
        ),
        description=(
            "Fetch the run, refuse unless it is in status action_required, "
            "show what gets approved, ask y/N on a TTY (or take --yes) and "
            "approve it. The run then starts with the secrets its workflow "
            "may use; an approval cannot be taken back."
        ),
        epilog=examples(
            "pkgmgr actions approve alice/mytool 1234567890",
            "pkgmgr actions approve alice/mytool 1234567890 --yes",
        ),
        formatter_class=ExamplesHelpFormatter,
    )
    approve.add_argument("repo", metavar="OWNER/REPO", help="Repository of the run.")
    approve.add_argument(
        "run_id",
        metavar="RUN_ID",
        help="Id of the workflow run, as `pkgmgr actions pending` prints it.",
    )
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
        title="subcommands",
        metavar="<subcommand>",
        required=True,
    )
    _add_pending(actions_subparsers)
    _add_approve(actions_subparsers)
