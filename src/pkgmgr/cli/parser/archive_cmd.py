from __future__ import annotations

import argparse

from pkgmgr.cli.output.helptext import add_command, examples


def add_archive_subparser(subparsers: argparse._SubParsersAction) -> None:
    """Register the archive subcommand.

    Walks a directory of numbered ``NNN-topic.md`` files, promotes every
    file without an open ``[ ]`` task item into the ``## Archive``
    section of the README there, then deletes the source file.
    """
    parser = add_command(
        subparsers,
        "archive",
        "Add finished requirement files (NNN-topic.md) to the archive list of the "
        "README and delete them. Takes --dry-run.",
        description=(
            "Read the Markdown files named NNN-topic.md in the directory, add the "
            "title of every file without an open `[ ]` item to the ## Archive "
            "section of the README, and delete the file. A file with an open item, "
            "also in a numbered list or a quote, stays, and so does one without a "
            "# heading. The directory must be a "
            "real one in the git repository of the current directory. --dry-run "
            "prints the changes and writes nothing."
        ),
        epilog=examples("pkgmgr archive --dry-run", "pkgmgr archive"),
    )
    parser.add_argument(
        "directory",
        nargs="?",
        default="docs/requirements",
        help=(
            "Directory to scan for archivable Markdown files. "
            "Defaults to docs/requirements (relative to the current "
            "working directory)."
        ),
    )
    parser.add_argument(
        "--readme",
        default=None,
        help=(
            "Path to the README that holds the ## Archive index. "
            "Defaults to <directory>/README.md, which must not be a "
            "symbolic link."
        ),
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print planned changes without modifying or deleting anything.",
    )
    parser.add_argument(
        "--include-template",
        action="store_true",
        help=(
            "Also archive and delete 000-template.md. Off by default "
            "because contributor guides typically reference it."
        ),
    )
