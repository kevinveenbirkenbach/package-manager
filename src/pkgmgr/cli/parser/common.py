from __future__ import annotations

import argparse

EXAMPLES_HEADING = "examples:"

IDENTIFIERS_HELP = (
    "Repository identifier: provider/account/repository, the repository "
    "name when it is unique in the config, or the alias. Default: the "
    "repository that holds the current directory."
)
PREVIEW_HELP = (
    "Dry run: print what would be run or written and change nothing. "
    "Has no effect on a command that only reads."
)
LIST_HELP = (
    "Print the selected repositories and stop. Only `pkgmgr release` "
    "honours it; every other command ignores it."
)
ARGS_HELP = (
    "Append everything after it to the tool this command runs (git, "
    "docker, make). Must come last. Has no effect on a command that runs "
    "no such tool."
)


class SortedSubParsersAction(argparse._SubParsersAction):
    """
    Attributes:
        _choices_actions: the subcommands, kept sorted by name so the help
            lists them alphabetically.
    """

    def add_parser(self, name, **kwargs):
        parser = super().add_parser(name, **kwargs)
        self._choices_actions.sort(key=lambda a: a.dest)
        return parser


class ExamplesHelpFormatter(argparse.HelpFormatter):
    """
    Attributes:
        _width: the line width argparse wraps to. Description and epilog
            are wrapped paragraph by paragraph; a paragraph with an
            indented line, such as ``examples:`` and its commands, keeps
            its line breaks.
    """

    def _fill_text(self, text: str, width: int, indent: str) -> str:
        wrap = super()._fill_text
        return "\n\n".join(
            "\n".join(indent + line for line in paragraph.splitlines())
            if "\n  " in paragraph
            else wrap(paragraph, width, indent)
            for paragraph in text.strip("\n").split("\n\n")
        )


def examples(*commands: str) -> str:
    """
    Args:
        commands: example command lines, most common first; a line that
            starts with ``#`` explains the command below it.

    Returns:
        The epilog paragraph ``examples:`` with one indented line each,
        which ExamplesHelpFormatter prints without rewrapping.
    """
    return "\n".join([EXAMPLES_HEADING, *(f"  {command}" for command in commands)])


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
        help=(
            "Select every repository in the config that is not marked "
            "ignore. A command that asks before it changes something asks "
            "once per repository; `yes | pkgmgr <command> --all` answers "
            "yes to every question."
        ),
    )

    _add_option_if_missing(
        subparser,
        "--category",
        nargs="+",
        default=[],
        help=(
            "Select the repositories whose category contains the text or "
            "matches /regex/, ignoring case. With several patterns every "
            "one must match."
        ),
    )

    _add_option_if_missing(
        subparser,
        "--string",
        default="",
        help=(
            "Select the repositories whose provider, account, repository, "
            "alias, description or directory contains the text or matches "
            "/regex/, ignoring case."
        ),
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
        help="Leave out warnings and info messages.",
    )

    _add_option_if_missing(
        subparser,
        "--no-verification",
        action="store_true",
        default=False,
        help=(
            "Skip the check against the commit and GPG keys that the config "
            "declares as verified for a repository."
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
        default="ssh",
        help=(
            "How to clone a repository that is missing: ssh, https, or "
            "shallow (https, newest commit only). Default: ssh."
        ),
    )

    _add_option_if_missing(
        subparser,
        "--silent",
        action="store_true",
        help=(
            "Go on with the other repositories when one fails, and report "
            "the failure as a warning instead of an error."
        ),
    )
