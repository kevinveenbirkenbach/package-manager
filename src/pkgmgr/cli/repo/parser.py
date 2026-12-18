from __future__ import annotations

import argparse


def add_repo_subparsers(subparsers: argparse._SubParsersAction) -> None:
    repo = subparsers.add_parser(
        "repo",
        help="Manage a repository's hosting settings.",
    )
    repo_sub = repo.add_subparsers(dest="subcommand", required=True)
    configure = repo_sub.add_parser(
        "configure",
        help="Check or apply .github/repository.yml against GitHub.",
    )
    configure.add_argument(
        "directory",
        help="Local clone holding .github/repository.yml.",
    )
    mode = configure.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--check",
        action="store_true",
        help=(
            "Compare the declaration with the GitHub repository behind "
            "DIRECTORY's origin remote, read-only; exits 1 on drift."
        ),
    )
    mode.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate the declaration and print it merged over its profiles.",
    )
    mode.add_argument(
        "--apply",
        action="store_true",
        help="Write the declaration to GitHub (not available yet; exits 2).",
    )
