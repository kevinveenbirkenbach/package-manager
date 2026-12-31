from __future__ import annotations

import os
import re
from collections.abc import Iterable
from dataclasses import dataclass

from pkgmgr.core.text import visible

FOLDER = os.path.join("docs", "changelog")
ITEM = r"[-*][ \t]+\[[^\]\n]*\]\([^)\n]*docs/changelog/([^)/\n]+)\)[ \t]*"
LINK = (
    r"^ {0,3}\[(?P<label>[^\]\n]+)\]:[ \t]*(?:\n[ \t]*)?(?:<[^>\n]*>|[^\s<]\S*)"
    r"""(?:[ \t]+(?:"[^"\n]*"|'[^'\n]*'|\([^)\n]*\)))?[ \t]*$"""
)
LIST = re.compile(
    rf"^##[ \t]+(?:Older Releases|Archive(?=[ \t]*\n\s*{ITEM}$))[ \t]*(?:\n|\Z)"
    rf"(?P<lines>.*?)(?=^##[ \t]|{LINK}|\Z)",
    re.MULTILINE | re.IGNORECASE | re.DOTALL,
)
_SUFFIX = r"[-+][0-9A-Za-z.+-]+"
RELEASE = re.compile(
    rf"^##[ \t]+\[v?(\d+\.\d+\.\d+(?:{_SUFFIX})?)\]([^\n]*)", re.MULTILINE | re.ASCII
)
SECTION = re.compile(r"^##?[ \t][^\n]*|^[^\n]+(?=\n=+[ \t]*$)", re.MULTILINE)
_FENCE = re.compile(r"[ \t]*(?:(?:[-*+]|\d+[.)])[ \t]+)*(`{3,}(?=[^`]*$)|~{3,})")
_DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b", re.ASCII)
FILE = re.compile(
    rf"(\d{{3,}})\.(\d{{3,}})\.(\d{{3,}})({_SUFFIX}?)?-(\d{{4}}-\d{{2}}-\d{{2}})\.md",
    re.ASCII,
)
CORE = re.compile(r"(\d+)\.(\d+)\.(\d+)(.*)")


class ChangelogArchiveError(RuntimeError):
    pass


@dataclass(frozen=True)
class Entry:
    """
    Attributes:
        version: the version of a release, without a `v` in front.
        date: the day of the release, empty when its heading names none.
        text: the heading and everything below it up to the next release.
        links: the addresses at the end of the changelog that the text refers to.
    """

    version: str
    date: str
    text: str
    links: tuple[str, ...]

    def heading(self) -> str:
        return visible(self.text.partition("\n")[0].rstrip())

    def file_name(self) -> str:
        """
        Returns:
            The name of its file: the version with three digits for each number, so
            that a folder shows the releases in their order, and the date.

        Raises:
            ChangelogArchiveError: its heading has no date.
        """
        if not self.date:
            raise ChangelogArchiveError(
                f"'{self.heading()}' in CHANGELOG.md names no date, and the file of "
                f"that release needs one. Write '## [{visible(self.version)}] - "
                "YYYY-MM-DD' there."
            )
        major, minor, patch, rest = CORE.fullmatch(self.version).groups()
        numbers = ".".join(number.zfill(3) for number in (major, minor, patch))
        return f"{numbers}{rest}-{self.date}.md"

    def page(self) -> str:
        """
        Returns:
            The text of its file.
        """
        title = f"# {self.version} ({self.date})"
        links = ["\n".join(self.links)] if self.links else []
        return "\n\n".join([title, self.text.rstrip(), *links]) + "\n"


def _order(name: str) -> tuple[int, int, int, bool, str, str]:
    major, minor, patch, rest, date = FILE.fullmatch(name).groups()
    return int(major), int(minor), int(patch), rest is None, rest or "", date


def archived(names: Iterable[str]) -> list[str]:
    """
    Args:
        names: the names of the files directly in the folder for older releases.

    Returns:
        Those that hold a release, the highest version first.
    """
    return sorted(filter(FILE.fullmatch, names), key=_order, reverse=True)


def version_in(name: str) -> str:
    """
    Args:
        name: the name of a file that holds a release.

    Returns:
        Its version as the changelog writes it.
    """
    major, minor, patch, _, rest, _ = _order(name)
    return f"{major}.{minor}.{patch}{rest}"


def outline(text: str) -> str:
    """
    Returns:
        The text with blanks in place of each code block, because a line in there is no
        heading.
    """
    fence, lines = "", []
    for line in text.split("\n"):
        opened = None if fence else _FENCE.match(line)
        lines.append(" " * len(line) if fence or opened else line)
        if opened:
            fence = opened[1]
        elif fence and line.strip().startswith(fence) and not line.strip().strip(fence):
            fence = ""
    return "\n".join(lines)


def without_links(text: str) -> tuple[str, list[str]]:
    """
    Returns:
        The text without the addresses of its links that stand at the end, and these.
    """
    lines = text.split("\n")
    end = len(lines)
    while end and (not lines[end - 1].strip() or re.match(LINK, lines[end - 1])):
        end -= 1
    links = [line for line in lines[end:] if line.strip()]
    return ("\n".join([*lines[:end], ""]) if links else text), links


def refers(text: str, label: str) -> bool:
    return f"[{label}]".casefold() in text.casefold()


def split(changelog: str) -> tuple[str, list[Entry], list[str]]:
    """
    Args:
        changelog: the text of a Markdown changelog.

    Returns:
        What stands above its first release, its releases in the order of the file, and
        the addresses of links at its end. The list of the older releases is part of
        none.
    """
    text, links = without_links(LIST.sub("", changelog))
    found = [*RELEASE.finditer(text)]
    ends = [*(entry.start() for entry in found[1:]), len(text)]
    entries = []
    for entry, end in zip(found, ends):
        body = text[entry.start() : end]
        used = (k for k in links if refers(body, re.match(LINK, k)["label"]))
        date = "".join(_DATE.findall(entry[2])[:1])
        entries.append(Entry(entry[1], date, body, tuple(used)))
    return text[: found[0].start()] if found else text, entries, links
