from __future__ import annotations

import re
from pathlib import Path

from tests.integration.release._case import PullRequestCase, git

HEADING = re.compile(r"(?m)^## \[(\d+\.\d+\.\d+)\]")
LISTED = re.compile(r"\(docs/changelog/([^)]+)\)")
FORMED = """The archive keeps the changelog short.

\u26a0\ufe0f Breaking:

- Command: the old name is gone

\U0001f5d1\ufe0f Removed:

- Command: the old name

\U0001f465 Contributors:

- [Kevin Veen-Birkenbach](https://veen.world): archive"""
DEBIAN = "packaging/debian/changelog"
DEBIAN_TEXT = """proj (0.8.0-1) unstable; urgency=medium

  Old

 -- Me <me@example.org>  Thu, 09 Jan 2025 00:00:00 +0000
"""
SPEC = "packaging/fedora/proj.spec"
SPEC_TEXT = """Name: proj
Version: 0.8.0
Release: 1
Summary: scratch
License: MIT

%description
Scratch.

%changelog
* Thu Jan 09 2025 Me <me@example.org> - 0.8.0-1
- Old
"""
MOVED = ["000.001.000-2025-01-02.md", "000.002.000-2025-01-03.md"]
DETAILS = "docs/changelog/details/0.1.0.md"
DATED_DETAILS = "docs/changelog/details/000.001.000-2025-01-01.md"


def entry(number: int) -> str:
    """
    Args:
        number: which release it is, from 1 on.

    Returns:
        Its text in a changelog.
    """
    day = f"{2025 + number // 28}-01-{number % 28 + 1:02d}"
    return f"## [0.{number}.0] - {day}\n\n- Change {number}\n\n"


def changelog_of(count: int) -> str:
    """
    Args:
        count: how many releases it names.
    """
    return "# Changelog\n\n" + "".join(entry(n) for n in range(count, 0, -1))


class ArchiveCase(PullRequestCase):
    def setUp(self) -> None:
        super().setUp()
        self.changelog = Path(self.repo, "CHANGELOG.md")
        self.folder = Path(self.repo, "docs", "changelog")

    def write(self, files: dict[str, str]) -> None:
        """
        Args:
            files: the text of each file by its path, which get into one commit.
        """
        for name, text in files.items():
            path = Path(self.repo, name)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        git(self.repo, "add", *files)
        self.commit()
        git(self.repo, "push", "-q", "origin", "feat")

    def released_before(self, count: int) -> None:
        """
        Args:
            count: how many releases the changelog names; the server has the tag of
                the newest, and docs/changelog/ exists, with pages that hold no
                archived release.
        """
        pages = {
            "docs/changelog/README.md": "# Older releases\n",
            DETAILS: "# Every point of 0.1.0\n",
            DATED_DETAILS: "# Every point of 0.1.0\n",
        }
        self._start(count, pages)

    def released_without_folder(self, count: int) -> None:
        self._start(count, {})

    def _start(self, count: int, pages: dict[str, str]) -> None:
        self.write({"CHANGELOG.md": changelog_of(count), **pages})
        git(self.canonical, "tag", f"v0.{count}.0", self.init)
        git(self.repo, "fetch", "-q", "--tags", "origin")

    def release(self, *options: str) -> tuple[int, str]:
        return self.release_with(FORMED, *options)

    def release_with(self, text: str, *options: str) -> tuple[int, str]:
        given = ("-m", text, "--force", "--no-publish")
        return self.pkgmgr("release", "patch", *given, *options)

    def released(self, *options: str) -> str:
        code, out = self.release(*options)
        self.assertEqual(code, 0, out)
        return out

    def files(self) -> list[str]:
        """
        Returns:
            The files directly in the folder for older releases, without README.md.
        """
        names = (path.name for path in self.folder.iterdir() if path.is_file())
        return sorted(name for name in names if name != "README.md")

    def places(self) -> dict[str, list[str]]:
        """
        Returns:
            The files that hold each version, one more time for each heading.
        """
        found: dict[str, list[str]] = {}
        for path in (self.changelog, *(self.folder / name for name in self.files())):
            for version in HEADING.findall(path.read_text(encoding="utf-8")):
                found.setdefault(version, []).append(path.name)
        return found

    def assert_each_stands_once(self, count: int, *new: str) -> None:
        """
        Args:
            count: how many releases stood there before, as released_before wrote them.
            new: the versions that came since.
        """
        names = ["CHANGELOG.md", *(f"docs/changelog/{name}" for name in self.files())]
        everything = "".join(
            Path(self.repo, name).read_text(encoding="utf-8") for name in names
        )
        places = self.places()
        self.assertEqual({*places}, {f"0.{n}.0" for n in range(1, count + 1)} | {*new})
        for version, where in places.items():
            self.assertEqual(len(where), 1, (version, where))
        for number in range(1, count + 1):
            self.assertEqual(everything.count(entry(number).rstrip() + "\n"), 1)

    def assert_list_fits(self) -> None:
        text = self.changelog.read_text(encoding="utf-8")
        head, _, listed = text.partition("\n## Older Releases\n\n")
        self.assertEqual(len(HEADING.findall(head)), 7)
        self.assertEqual(LISTED.findall(listed), sorted(self.files(), reverse=True))
        self.assertEqual(len(listed.splitlines()), len(self.files()))
