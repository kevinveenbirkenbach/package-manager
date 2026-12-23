from __future__ import annotations

import argparse

from pkgmgr.cli.output.helptext import ExamplesHelpFormatter, examples


def add_repo_subparsers(subparsers: argparse._SubParsersAction) -> None:
    """
    Args:
        subparsers: the top-level subparsers that get ``repo``.
    """
    repo = subparsers.add_parser(
        "repo",
        help=(
            "Compare .github/repository.yml with the settings on GitHub, or "
            "write them there: repo configure."
        ),
        description=(
            "Work with the GitHub settings that a repository declares in "
            ".github/repository.yml."
        ),
    )
    repo_sub = repo.add_subparsers(
        dest="subcommand",
        title="subcommands",
        metavar="<subcommand>",
        required=True,
    )
    configure = repo_sub.add_parser(
        "configure",
        help=(
            "Compare .github/repository.yml with GitHub (--check, "
            "--dry-run) or write it to GitHub (--apply)."
        ),
        description=(
            "A repository can declare its GitHub settings, secrets and "
            "variables in .github/repository.yml. One of --check, --dry-run "
            "and --apply is required; only --apply writes. A directory "
            "without that file is reported as not configured, with exit "
            "code 0. Exit code 2 means the declaration or GitHub refused. "
            "Uses the gh CLI and its login."
        ),
        epilog=examples(
            "pkgmgr repo configure . --check",
            "pkgmgr repo configure . --dry-run",
            "pkgmgr repo configure . --apply",
            "pkgmgr repo configure . --apply --rotate DEPLOY_TOKEN",
        ),
        formatter_class=ExamplesHelpFormatter,
    )
    configure.add_argument(
        "directory",
        help=(
            "Working copy that holds .github/repository.yml; its origin "
            "remote names the GitHub repository."
        ),
    )
    _add_modes(configure)
    _add_rotation(configure)


def _add_modes(configure: argparse.ArgumentParser) -> None:
    """
    Args:
        configure: the ``repo configure`` parser that gets --check,
            --dry-run and --apply, of which exactly one is required.
    """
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
    """
    Args:
        configure: the ``repo configure`` parser that gets --rotate and
            --rotate-all.
    """
    configure.add_argument(
        "--rotate",
        action="append",
        default=[],
        metavar="SECRET",
        help=(
            "Send this declared secret again, read anew from its source: NAME "
            "in every scope, ENV:NAME in environment ENV, :NAME in the "
            "repository scope. Repeatable. Needs --dry-run or --apply."
        ),
    )
    configure.add_argument(
        "--rotate-all",
        action="store_true",
        help=(
            "Send every declared secret again, read anew from its source. "
            "Needs --dry-run or --apply."
        ),
    )
