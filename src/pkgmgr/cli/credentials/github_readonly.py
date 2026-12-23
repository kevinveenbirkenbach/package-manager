from __future__ import annotations

import argparse
import re
import sys

from pkgmgr.cli.output.helptext import ExamplesHelpFormatter, add_command, examples
from pkgmgr.core.credentials.github_readonly import (
    WARN_DAYS,
    owner_dir,
    owner_login,
    run_check,
    run_gh,
    run_guided,
    run_setup,
    stored_token,
)

REPO = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
END_OF_OPTIONS = "--"
STRAY_ERROR = (
    "pkgmgr credentials github-readonly: error: setup takes no positional "
    "arguments; paste the token when asked or pipe it on stdin (the arguments "
    "were not printed)"
)


def owner_name(value: str) -> str:
    """
    Args:
        value: an --owner entry.

    Returns:
        The GitHub login, lower-cased.

    Raises:
        argparse.ArgumentTypeError: when it is no GitHub login.
    """
    try:
        return owner_login(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError(str(error)) from error


def repo_name(value: str) -> str:
    """
    Args:
        value: a --repos or --repo entry.

    Returns:
        The value when it is OWNER/REPO with a valid owner login.

    Raises:
        argparse.ArgumentTypeError: when it is not.
    """
    if not REPO.match(value) or value.split("/", 1)[1] in {".", ".."}:
        raise argparse.ArgumentTypeError(f"{value!r} is not OWNER/REPO")
    owner_name(value.split("/", 1)[0])
    return value


def non_negative(value: str) -> int:
    """
    Args:
        value: the --warn-days entry.

    Returns:
        The value as an int.

    Raises:
        argparse.ArgumentTypeError: when it is no int >= 0.
    """
    try:
        days = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError(f"{value!r} is no integer") from error
    if days < 0:
        raise argparse.ArgumentTypeError("--warn-days must be >= 0")
    return days


def _owner_option(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--owner",
        type=owner_name,
        required=True,
        metavar="OWNER",
        help="The GitHub user or organization the token belongs to.",
    )


def _add_setup(actions: argparse._SubParsersAction) -> None:
    setup = add_command(
        actions,
        "setup",
        "Store OWNER's token: guided on a terminal, else read from stdin. "
        "Refused unless it is a classic token with only read: scopes or a "
        "fine-grained one GitHub proves to lack every probed write "
        "permission.",
    )
    _owner_option(setup)
    setup.add_argument("stray", nargs="*", help=argparse.SUPPRESS)


def _add_check(actions: argparse._SubParsersAction) -> None:
    check = add_command(
        actions,
        "check",
        "Verify each stored owner (or the given ones): modes, the token gh "
        "answers with, keyring shadowing, the read-only proof, expiry, and "
        "read, job-log and artifact access per repository.",
    )
    check.add_argument(
        "--owner",
        dest="owners",
        nargs="+",
        type=owner_name,
        default=[],
        metavar="OWNER",
        help="Owners to check (default: every stored one).",
    )
    check.add_argument(
        "--repos",
        nargs="+",
        type=repo_name,
        default=[],
        metavar="OWNER/REPO",
        help="Repositories to check (default: one the owner's token lists).",
    )
    check.add_argument(
        "--warn-days",
        type=non_negative,
        metavar="N",
        help=f"Warn when a token expires within N days (default: {WARN_DAYS}).",
    )


def _add_gh(actions: argparse._SubParsersAction) -> None:
    run = add_command(
        actions,
        "gh",
        "Run gh with the token of the owner of --repo, else of the gh "
        "-R/--repo option, else of GH_REPO, else of the current working copy's "
        "origin remote when it is its only github.com remote and no gh "
        "default repository is set. Commands that may show the token, such "
        "as gh auth, are refused.",
    )
    run.add_argument(
        "--repo",
        type=repo_name,
        metavar="OWNER/REPO",
        help="Picks the owner only; it is not handed to gh.",
    )
    run.add_argument(
        "gh_args",
        nargs=argparse.REMAINDER,
        metavar="-- GH_ARGS",
        help="The gh command and its arguments, after `--`.",
    )


def add_github_readonly_subparser(subparsers: argparse._SubParsersAction) -> None:
    parser = subparsers.add_parser(
        "github-readonly",
        help="Store, check and use read-only GitHub tokens, one per owner.",
        description=(
            "Keep one read-only GitHub token per owner in its own gh config dir "
            "under $XDG_CONFIG_HOME/pkgmgr/credentials/github-readonly/OWNER. "
            "setup, check and path exit with 0 for OK (WARN lines allowed), "
            "1 for FAIL and 2 for a usage error. gh exits with the exit code "
            "of gh, or with 1 when it refuses to run gh."
        ),
        epilog=examples(
            "pkgmgr credentials github-readonly setup --owner alice",
            "pkgmgr credentials github-readonly check",
            "pkgmgr credentials github-readonly gh --repo alice/mytool -- pr list",
        ),
        formatter_class=ExamplesHelpFormatter,
    )
    actions = parser.add_subparsers(
        dest="github_readonly_action",
        title="subcommands",
        metavar="<subcommand>",
        required=True,
    )
    _add_setup(actions)
    _add_check(actions)
    path = add_command(
        actions, "path", "Print OWNER's gh config dir; exit 1 when it holds no token."
    )
    _owner_option(path)
    _add_gh(actions)


def _gh_args(args: argparse.Namespace) -> list[str]:
    given = list(args.gh_args)
    return given[1:] if given[:1] == [END_OF_OPTIONS] else given


def _path(owner: str) -> int:
    config_dir = owner_dir(owner)
    if not stored_token(config_dir):
        print(
            f"pkgmgr credentials github-readonly: no token stored in {config_dir}",
            file=sys.stderr,
        )
        return 1
    print(config_dir)
    return 0


def handle_github_readonly(args: argparse.Namespace) -> None:
    action = args.github_readonly_action
    if action == "setup":
        if args.stray:
            print(STRAY_ERROR, file=sys.stderr)
            sys.exit(2)
        run = run_guided if sys.stdin.isatty() else run_setup
        sys.exit(run(args.owner, sys.stdin))
    if action == "check":
        warn_days = WARN_DAYS if args.warn_days is None else args.warn_days
        sys.exit(run_check(args.owners, args.repos, warn_days))
    if action == "path":
        sys.exit(_path(args.owner))
    sys.exit(run_gh(args.repo or "", _gh_args(args)))
