from __future__ import annotations

import argparse
import os
from typing import NoReturn

from pkgmgr.cli.output.helptext import (
    ALL_HELP,
    CATEGORY_HELP,
    IDENTIFIERS_HELP,
    LIST_HELP,
    STRING_HELP,
    ExamplesHelpFormatter,
)
from pkgmgr.core.git.urls import without_secrets

__all__ = [
    "DiscreetParser",
    "SortedSubParsersAction",
    "add_identifier_arguments",
    "add_install_update_arguments",
    "add_jobs_argument",
]

PREVIEW_HELP = (
    "Dry run: print what would be run or written and change nothing. "
    "Has no effect on a command that only reads."
)
ARGS_HELP = (
    "Pass everything after it to the tool this command runs (git, "
    "docker, make), each word as typed. Must come last. Has no effect on a "
    "command that runs no such tool."
)


class DiscreetParser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        """
        Args:
            message: what is wrong with the command line. argparse repeats the
                word that it does not take, which may be an address.

        Raises:
            SystemExit: always, with code 2, after the message went to stderr
                without a password.
        """
        super().error(without_secrets(message))


def _rest_options(parser: argparse.ArgumentParser) -> dict[str, str]:
    return {
        option: action.dest
        for action in parser._actions
        if action.nargs == argparse.REMAINDER
        for option in action.option_strings
    }


class SortedSubParsersAction(argparse._SubParsersAction):
    """
    Passes everything behind an option like `-a` on as typed. argparse itself
    ends such an option at a `--` and reads what follows as repository names.

    Attributes:
        _choices_actions: the subcommands, kept sorted by name so the help
            lists them alphabetically. Each command gets
            ExamplesHelpFormatter unless it names a formatter of its own.
    """

    def add_parser(self, name, **kwargs):
        kwargs.setdefault("formatter_class", ExamplesHelpFormatter)
        parser = super().add_parser(name, **kwargs)
        self._choices_actions.sort(key=lambda a: a.dest)
        return parser

    def __call__(self, parser, namespace, values, option_string=None):
        name, *words = values
        rest = _rest_options(self.choices[name])
        cut = next((at for at, word in enumerate(words) if word in rest), len(words))
        super().__call__(parser, namespace, [name, *words[:cut]], option_string)
        if cut < len(words):
            setattr(namespace, rest[words[cut]], words[cut + 1 :])


def _has_action(
    parser: argparse.ArgumentParser,
    *,
    positional: str | None = None,
    options: tuple[str, ...] = (),
) -> bool:
    """
    Args:
        parser: the parser to inspect.
        positional: name of a positional argument, e.g. "identifiers".
        options: option strings, e.g. "--preview", "-q".

    Returns:
        True when the parser already has that positional or one of the
        options.
    """
    for action in parser._actions:
        if positional and action.dest == positional:
            return True
        if options and any(opt in action.option_strings for opt in options):
            return True
    return False


def _add_positional_if_missing(
    parser: argparse.ArgumentParser,
    name: str,
    **kwargs,
) -> None:
    """
    Args:
        parser: the parser that gets the positional unless it has it.
        name: the positional's name.
        kwargs: passed on to add_argument.
    """
    if _has_action(parser, positional=name):
        return
    parser.add_argument(name, **kwargs)


def _add_option_if_missing(
    parser: argparse.ArgumentParser,
    *option_strings: str,
    **kwargs,
) -> None:
    """
    Args:
        parser: the parser that gets the option unless it has it, so a
            command can register its own wording first.
        option_strings: the option's flags.
        kwargs: passed on to add_argument.
    """
    if _has_action(parser, options=tuple(option_strings)):
        return
    parser.add_argument(*option_strings, **kwargs)


def add_identifier_arguments(subparser: argparse.ArgumentParser) -> None:
    """
    Args:
        subparser: the command parser that gets the repository selection
            (identifiers, --all, --category, --string, --tag) and the
            shared --preview, --list and --args options.
    """
    _add_positional_if_missing(
        subparser,
        "identifiers",
        nargs="*",
        help=IDENTIFIERS_HELP,
    )

    _add_option_if_missing(
        subparser,
        "--all",
        action="store_true",
        default=False,
        help=ALL_HELP,
    )

    _add_option_if_missing(
        subparser,
        "--category",
        nargs="+",
        default=[],
        help=CATEGORY_HELP,
    )

    _add_option_if_missing(
        subparser,
        "--string",
        default="",
        help=STRING_HELP,
    )

    _add_option_if_missing(
        subparser,
        "--tag",
        action="append",
        default=[],
        help=(
            "Select the repositories with a tag that contains the text or "
            "matches /regex/, ignoring case. Repeatable; every pattern must "
            "match."
        ),
    )

    _add_option_if_missing(
        subparser,
        "--preview",
        action="store_true",
        help=PREVIEW_HELP,
    )

    _add_option_if_missing(
        subparser,
        "--list",
        action="store_true",
        help=LIST_HELP,
    )

    _add_option_if_missing(
        subparser,
        "-a",
        "--args",
        dest="extra_args",
        nargs=argparse.REMAINDER,
        default=[],
        help=ARGS_HELP,
    )


def add_jobs_argument(subparser: argparse.ArgumentParser, verb: str) -> None:
    """
    Args:
        subparser: the parser of a command that can work on several repositories
            at once.
        verb: what the command does with them, for the help.
    """
    subparser.add_argument(
        "-j",
        "--jobs",
        type=int,
        default=min(os.cpu_count() or 4, 8),
        help=(
            f"How many repositories to {verb} at the same time. "
            "Default: the number of CPUs, at most 8. Use 1 to go one "
            "by one."
        ),
    )


def add_install_update_arguments(subparser: argparse.ArgumentParser) -> None:
    """
    Args:
        subparser: the install or update parser that gets the repository
            selection and the options both commands share.
    """
    add_identifier_arguments(subparser)

    _add_option_if_missing(
        subparser,
        "-q",
        "--quiet",
        action="store_true",
        help="Leave out most warnings and info messages.",
    )

    _add_option_if_missing(
        subparser,
        "--no-verification",
        action="store_true",
        default=False,
        help=(
            "Skip the check against the commit and GPG keys that the config "
            "declares as verified for a repository. One that pins keys still "
            "needs a signed version."
        ),
    )

    _add_option_if_missing(
        subparser,
        "--dependencies",
        action="store_true",
        help=(
            "Has no effect: the value reaches the installers, and none of "
            "them reads it."
        ),
    )

    _add_option_if_missing(
        subparser,
        "--clone-mode",
        choices=["ssh", "https", "shallow"],
        help=(
            "How to clone a repository that is missing: ssh, https, or "
            "shallow (https, without older commits). Default: clone_mode in its "
            "config entry, else ssh."
        ),
    )

    _add_option_if_missing(
        subparser,
        "--silent",
        action="store_true",
        help=(
            "Ask nothing, and exit with 0 although a repository failed; the "
            "failures are listed as warnings. A repository that fails its "
            "verification is skipped. When a signed version is missing, the "
            "exit code is 1 all the same."
        ),
    )
