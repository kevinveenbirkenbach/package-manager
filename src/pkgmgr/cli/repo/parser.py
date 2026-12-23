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
        help="Path of the local clone holding .github/repository.yml.",
    )
    _add_modes(configure)
    _add_rotation(configure)


def _add_modes(configure: argparse.ArgumentParser) -> None:
    mode = configure.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--check",
        action="store_true",
        help=(
            "Compare the declaration with the GitHub repository behind "
            "DIRECTORY's origin remote, read-only; exits 1 on drift, 2 when the "
            "file is invalid or a declared setting cannot be read."
        ),
    )
    mode.add_argument(
        "--dry-run",
        action="store_true",
        help=(
            "Print the declaration merged over its profiles, then one comment "
            "line per write --apply would make, read-only."
        ),
    )
    mode.add_argument(
        "--apply",
        action="store_true",
        help=(
            "Write every drifted setting and every missing secret to GitHub; "
            "archiving goes last, and waits for parts the token cannot read "
            "and for missing variables that declare no value. Then print each "
            "setting GitHub has no API for, with its page; exits 1 while a "
            "declared App is known to have no access."
        ),
    )


def _add_rotation(configure: argparse.ArgumentParser) -> None:
    configure.add_argument(
        "--rotate",
        action="append",
        default=[],
        metavar="SECRET",
        help=(
            "Send this declared secret again, read anew from its source: NAME "
            "in every scope, ENV:NAME in environment ENV, :NAME in the "
            "repository scope. Repeatable."
        ),
    )
    configure.add_argument(
        "--rotate-all",
        action="store_true",
        help="Send every declared secret again, read anew from its source.",
    )
