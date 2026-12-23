from __future__ import annotations

import argparse
import textwrap

EXAMPLES_HEADING = "examples:"
IDENTIFIERS_HELP = (
    "Repository identifier: provider/account/repository, the repository "
    "name when it is unique in the config, or the alias. Default: the "
    "repository that holds the current directory."
)
ALL_HELP = (
    "Select every repository in the config that is not marked ignore. A "
    "command that asks before it changes something asks once per "
    "repository; `yes | pkgmgr <command> --all` answers yes to every "
    "question, also to the one before a delete."
)
CATEGORY_HELP = (
    "Select the repositories whose category contains the text or matches "
    "/regex/, ignoring case. With several patterns every one must match."
)
STRING_HELP = (
    "Select the repositories whose provider, account, repository, alias, "
    "description or directory contains the text or matches /regex/, "
    "ignoring case."
)
LIST_HELP = (
    "Print the repositories the command would act on, with their directories, and stop."
)


class ExamplesHelpFormatter(argparse.HelpFormatter):
    """
    Attributes:
        _width: the line width argparse wraps to. Description and epilog
            are wrapped paragraph by paragraph; a paragraph with an
            indented line, such as ``examples:`` and its commands, keeps
            its line breaks. No line breaks inside a word, so an option
            such as ``--no-sign`` stays in one piece.
    """

    def _split_lines(self, text: str, width: int) -> list[str]:
        return textwrap.wrap(
            " ".join(text.split()),
            width,
            break_on_hyphens=False,
            break_long_words=False,
        )

    def _fill_text(self, text: str, width: int, indent: str) -> str:
        return "\n\n".join(
            "\n".join(indent + line for line in paragraph.splitlines())
            if "\n  " in paragraph
            else "\n".join(
                indent + line
                for line in self._split_lines(paragraph, width - len(indent))
            )
            for paragraph in text.strip("\n").split("\n\n")
        )


def examples(*commands: str) -> str:
    """
    Args:
        commands: example command lines, most common first.

    Returns:
        The epilog paragraph ``examples:`` with one indented line each,
        which ExamplesHelpFormatter prints without rewrapping.
    """
    return "\n".join([EXAMPLES_HEADING, *(f"  {command}" for command in commands)])


def add_command(
    subparsers: argparse._SubParsersAction, name: str, summary: str, **kwargs
) -> argparse.ArgumentParser:
    """
    Args:
        subparsers: the subparsers that get the command.
        name: the name of the command.
        summary: its one-line help in the list of commands.
        kwargs: passed on to ``add_parser``.

    Returns:
        The new parser. Its own help page starts with the summary unless a
        description is given, and it keeps the paragraphs of its texts.
    """
    kwargs.setdefault("description", summary)
    kwargs.setdefault("formatter_class", ExamplesHelpFormatter)
    return subparsers.add_parser(name, help=summary, **kwargs)
