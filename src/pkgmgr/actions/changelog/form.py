from __future__ import annotations

import re
import sys
from dataclasses import dataclass, field
from itertools import pairwise

from pkgmgr.core.text import visible

from .older import folder_beside

MOST_POINTS = 25
GROUPS = (
    "⚠️ Breaking",
    "✨ Added",
    "🔧 Changed",
    "🐛 Fixed",
    "🔒 Security",
    "🗑️ Removed",
    "⬆️ Upgrade notes",
    "👥 Contributors",
)
PEOPLE = GROUPS[-1]
_PERSON = "'- [Name](https://address): what they did'"
_SENTENCE = "one whole sentence that ends with a full stop"
_KNOWN = {title.partition(" ")[2].casefold(): title for title in GROUPS}
_NO_WORD = re.compile(r"[\W_]+")
_POINT = re.compile(r"\s*[-*+]\s")
_LINK = re.compile(r"(?:\]\(|<)https://[^\s/)>]")
_END = re.compile(r"""[.!?]["'”’)\]*_]*$""")
_QUOTES = "\"'\u201c\u201d\u2018\u2019()[]*_,;:"
_SHORT = re.compile(
    r"\w\.|(?:\w{1,2}\.){2,}|.*\.\.|(?:etc|vs|cf|ca|approx|incl|resp|nr"
    r"|dr|prof|mr|mrs|ms|st|jr|sr|inc|ltd|co|corp)\.",
    re.IGNORECASE,
)


class ChangelogFormError(RuntimeError):
    pass


@dataclass
class _Group:
    """
    Attributes:
        title: the group of GROUPS it is, empty for an unknown one.
        line: the number of its line.
        points: the number and the text of each point.
    """

    title: str
    line: int
    points: list[tuple[int, str]] = field(default_factory=list)


def _outer(group: _Group) -> list[tuple[int, str]]:
    """
    Returns:
        The points of the group that stand below no other point.
    """
    texts = [text.expandtabs(4) for _, text in group.points]
    depths = [len(text) - len(text.lstrip()) for text in texts]
    return [p for p, depth in zip(group.points, depths) if depth < depths[0] + 2]


def _is_one_sentence(text: str) -> bool:
    words = text.split()
    ends = (
        word
        for word, after in pairwise(words)
        if _END.search(word)
        and not (after[0].isdigit() or _SHORT.fullmatch(word.strip(_QUOTES)))
    )
    return bool(_END.search(words[-1])) and not any(ends)


def _group_of(line: str) -> str | None:
    """
    Args:
        line: a line of the text.

    Returns:
        The title of the group it means, also when it is not written like that. An
        empty text for a group that does not exist, None for no group.
    """
    is_heading = re.match(r"#+\s", line)
    if (
        _POINT.match(line)
        or line[:1].isspace()
        or (_END.search(line) and not is_heading)
    ):
        return None
    known = _KNOWN.get(_NO_WORD.sub(" ", line).strip().casefold())
    is_title = is_heading or line.rstrip(" *_").endswith(":")
    return known or ("" if is_title else None)


class _Form:
    """
    Args:
        text: the text of a release.

    Attributes:
        findings: what is not as it should be, by the number of its line.
    """

    def __init__(self, text: str) -> None:
        self.findings: list[tuple[int, str]] = []
        self._lines = text.split("\n")
        self._groups: list[_Group] = []
        self._body(self._summary())
        self._order()
        self._count()
        self._people()

    def _find(self, line: int, fault: str) -> None:
        self.findings.append((line, fault))

    def _is_title(self, at: int) -> bool:
        """
        Args:
            at: the place of a line in the first paragraph.

        Returns:
            Whether a group starts there, and not only a line of the sentence that
            ends with a colon.
        """
        after = "".join(self._lines[at + 1 : at + 2])
        title = _group_of(self._lines[at])
        return bool(title) or (
            title == "" and not (after.strip() and not _POINT.match(after))
        )

    def _summary(self) -> int:
        """
        Returns:
            How many lines stand before the first group.
        """
        lines = self._lines
        start = next((n for n, line in enumerate(lines) if line.strip()), len(lines))
        end = start
        while end < len(lines) and lines[end].strip():
            if _POINT.match(lines[end]) or self._is_title(end):
                break
            end += 1
        text = " ".join(lines[start:end])
        if not text:
            self._find(
                start + 1, f"nothing says in short what is new, write {_SENTENCE}"
            )
        elif not _is_one_sentence(text):
            self._find(start + 1, f"'{visible(text)}' is not that, write {_SENTENCE}")
        return end

    def _body(self, start: int) -> None:
        for number, line in enumerate(self._lines[start:], start + 1):
            if not line.strip():
                continue
            title = _group_of(line)
            if title is not None:
                self._title(number, line, title)
            elif _POINT.match(line):
                self._point(number, line)
            elif line[0].isspace() and self._groups and self._groups[-1].points:
                above, text = self._groups[-1].points[-1]
                self._groups[-1].points[-1] = above, f"{text} {line.strip()}"
            else:
                self._find(
                    number,
                    f"'{visible(line)}' is neither a group nor a point, write it as "
                    "'- ...' below a group, or put two spaces in front when it goes on "
                    "with the point above",
                )

    def _title(self, number: int, line: str, title: str) -> None:
        self._groups.append(_Group(title, number))
        if not title:
            groups = ", ".join(f"'{known}:'" for known in GROUPS)
            self._find(
                number, f"'{visible(line)}' is no group, write one of these: {groups}"
            )
        elif line.rstrip() != f"{title}:":
            self._find(
                number,
                f"'{visible(line)}' is not how that group is written, write '{title}:' "
                "with exactly this emoji",
            )
        elif number > 1 and self._lines[number - 2].strip():
            self._find(number, f"write an empty line above '{title}:'")

    def _point(self, number: int, line: str) -> None:
        if self._groups:
            self._groups[-1].points.append((number, line))
        else:
            self._find(
                number,
                f"'{visible(line)}' stands in no group, write a line such as "
                f"'{GROUPS[1]}:' above it",
            )

    def _order(self) -> None:
        above: list[str] = []
        for group in filter(lambda group: group.title, self._groups):
            title = group.title
            later = [t for t in above if GROUPS.index(t) > GROUPS.index(title)]
            if title in above:
                self._find(
                    group.line,
                    f"'{title}:' stands there twice, write its points below the first",
                )
            elif later:
                self._find(group.line, f"write '{title}:' above '{later[0]}:'")
            above.append(title)
            if not group.points:
                way = f"write {_PERSON} below" if title == PEOPLE else "leave it out"
                self._find(group.line, f"'{title}:' has no point, {way}")

    def _count(self) -> None:
        groups = (group for group in self._groups if group.title != PEOPLE)
        points = [number for group in groups for number, _ in group.points]
        if len(points) > MOST_POINTS:
            self._find(
                points[MOST_POINTS],
                f"point {MOST_POINTS + 1} of {len(points)} starts here, and a release "
                f"shows at most {MOST_POINTS}, write the most important ones and put "
                "all of them into docs/changelog/details/<version>.md",
            )

    def _people(self) -> None:
        people = [group for group in self._groups if group.title == PEOPLE]
        if not people:
            self._find(
                len(self._lines) + 1,
                f"nobody is named, write '{PEOPLE}:' and below it {_PERSON}",
            )
        for number, text in (person for group in people for person in _outer(group)):
            if not _LINK.search(text):
                self._find(
                    number,
                    f"'{visible(text)}' has no link that starts with https://, write "
                    f"{_PERSON}",
                )


def form_findings(text: str) -> list[str]:
    """
    Args:
        text: the text of a release, which stays as it is.

    Returns:
        Each line that does not fit the form of requirement 017, with what to write
        there instead.
    """
    found = sorted(_Form(text).findings)
    return [f"line {number} of the text: {fault}." for number, fault in found]


def refusal_of(findings: list[str]) -> str:
    """
    Args:
        findings: what form_findings returned.

    Returns:
        The reason for a release that stops because of them.
    """
    listed = "\n".join(f"  - {finding}" for finding in findings)
    return (
        "The text of the release does not have the form that goes with docs/changelog/"
        f":\n{listed}"
    )


def refused_by_form(changelog_path: str, text: str) -> list[str]:
    """
    Args:
        changelog_path: the changelog the text is for.
        text: what somebody wrote in the editor.

    Returns:
        What form_findings finds; nothing in a repository without docs/changelog/.

    Raises:
        ChangelogFormError: that repository has the folder, and there is no text.
    """
    if folder_beside(changelog_path) is None:
        return []
    if not text.strip():
        raise ChangelogFormError(
            "A repository with docs/changelog/ needs a text for each release. Write it "
            f"in the editor or give it with --message: {_SENTENCE}, then the groups."
        )
    return form_findings(text)


def refuse_other_form(changelog_path: str, text: str | None) -> None:
    """
    Args:
        changelog_path: the changelog the text is for.
        text: the text of the release, None when nobody gave one.

    Raises:
        ChangelogFormError: the repository has docs/changelog/, and the text does not
            have the form that goes with it, or is missing where no editor opens.
    """
    if text is None and sys.stdin.isatty():
        return
    findings = refused_by_form(changelog_path, text or "")
    if findings:
        raise ChangelogFormError(refusal_of(findings))
