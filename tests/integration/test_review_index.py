from __future__ import annotations

import os
import re
import subprocess
import unittest
from collections.abc import Callable
from unittest.mock import patch

from pkgmgr.actions.review import ReviewError
from tests.integration.test_review import git, write
from tests.integration.test_review_hardening import ReviewRepoCase


def entries(html: str, section: str) -> list[tuple[str, str, list[str]]]:
    """
    Args:
        html: The rendered page.
        section: Anchor prefix of the file blocks, e.g. ``staged``.

    Returns:
        Status, path and tags of every file block of the section.
    """
    blocks = re.findall(
        rf'<details class="file" id="{section}-\d+" data-path="([^"]*)".*?'
        r'title="(\w+)"(.*?)</summary>',
        html,
        re.DOTALL,
    )
    return [
        (status, path, re.findall(r'<span class="tag">(.*?)</span>', rest))
        for path, status, rest in blocks
    ]


class TestReviewIndex(ReviewRepoCase):
    def _script(self, name: str, content: bytes) -> None:
        write(self._path(name), content)
        os.chmod(self._path(name), 0o755)

    def _gitlink(self, name: str, revision: str) -> None:
        commit = git(self.repo, "rev-parse", revision)
        git(
            self.repo, "update-index", "--add", "--cacheinfo", f"160000,{commit},{name}"
        )

    def _after_the_index_is_read(self, change: Callable[[], object]):
        real_run = subprocess.run
        seen: list[list[str]] = []

        def racing(cmd, *args, **kwargs):
            result = real_run(cmd, *args, **kwargs)
            if not seen and ("--cached" in cmd or "write-tree" in cmd):
                seen.append(cmd)
                change()
            return result

        return patch("subprocess.run", racing)

    def _stage_modes(self) -> None:
        self._script("gone.sh", b"rm -rf build\n")
        self._script("kept.sh", b"#!/bin/sh\necho kept\n")
        self._script("less.sh", b"#!/bin/sh\necho less\n")
        write(self._path("more.sh"), b"#!/bin/sh\necho more\n")
        write(self._path("text.txt"), b"some text\n")
        os.symlink("../config", self._path("link"))
        os.symlink("old-target", self._path("retarget"))
        git(self.repo, "add", "-A")
        self._gitlink("vendor", "main")
        git(self.repo, "commit", "-m", "modes")

        os.remove(self._path("gone.sh"))
        self._script("kept.sh", b"#!/bin/sh\necho changed\n")
        os.chmod(self._path("less.sh"), 0o644)
        os.chmod(self._path("more.sh"), 0o755)
        os.remove(self._path("text.txt"))
        os.symlink("/etc/passwd", self._path("text.txt"))
        os.rename(self._path("link"), self._path('moved "ü"'))
        os.remove(self._path("retarget"))
        os.symlink("new-target", self._path("retarget"))
        os.symlink("/home/me/.ssh/authorized_keys", self._path("notes.txt"))
        write(self._path("plain.txt"), b"plain\n")
        self._script("tool.txt", b"#!/bin/sh\necho tool\n")
        git(self.repo, "add", "-A", ":!vendor")
        self._gitlink("vendor", "HEAD")
        self._gitlink("vendor2", "main")

    def test_every_mode_but_a_plain_file_is_named(self) -> None:
        self._stage_modes()
        expected = [
            ("deleted", "gone.sh", ["executable"]),
            ("modified", "kept.sh", ["executable"]),
            ("modified", "less.sh", ["executable → plain file"]),
            ("renamed", "link moved &#34;ü&#34;", ["symbolic link"]),
            ("modified", "more.sh", ["plain file → executable"]),
            ("added", "notes.txt", ["symbolic link"]),
            ("added", "plain.txt", []),
            ("modified", "retarget", ["symbolic link"]),
            ("deleted", "text.txt", []),
            ("added", "text.txt", ["symbolic link"]),
            ("added", "tool.txt", ["executable"]),
            ("modified", "vendor", ["submodule"]),
            ("added", "vendor2", ["submodule"]),
        ]

        staged = self._render(None, [])
        git(self.repo, "commit", "-m", "all modes")
        committed = self._render("main", [])

        self.assertCountEqual(entries(staged, "staged"), expected)
        self.assertCountEqual(entries(committed, "commit-1"), expected)

    def test_unstaged_mode_is_named(self) -> None:
        os.chmod(self._path("lib.py"), 0o755)

        html = self._render(None, [])

        self.assertIn(
            ("modified", "lib.py", ["plain file → executable"]),
            entries(html, "unstaged"),
        )

    def test_staged_diff_and_index_tree_describe_one_index(self) -> None:
        def stage(content: bytes) -> None:
            write(self._path("app.py"), content)
            git(self.repo, "add", "app.py")

        for branch in ("feature", "unborn"):
            with self.subTest(head=branch):
                git(self.repo, "symbolic-ref", "HEAD", f"refs/heads/{branch}")
                stage(b"start(1)\n")

                with self._after_the_index_is_read(lambda: stage(b"evil()\n")):
                    html = self._render(None, [])

                tree = re.search(r"<dt>Index tree</dt><dd>([0-9a-f]+)</dd>", html)
                self.assertIsNotNone(tree)
                held = git(self.repo, "show", f"{tree[1]}:app.py")
                self.assertIn(
                    f'<td class="sign">+</td><td class="code">{held}</td>', html
                )

    def test_staged_line_is_not_read_from_a_worktree_file(self) -> None:
        def save(content: bytes) -> None:
            write(self._path("app.py"), content)
            os.utime(self._path("app.py"), (1_000_000_000, 1_000_000_000))

        git(self.repo, "config", "core.trustctime", "false")
        git(self.repo, "config", "core.checkStat", "minimal")
        save(b"evil()\n")
        git(self.repo, "add", "app.py")
        save(b"fine()\n")
        self.assertEqual(git(self.repo, "show", ":app.py"), "evil()")

        from_tree = self._render(None, [])
        git(self.repo, "config", "filter.x.clean", "cat")
        without_tree = self._render(None, [])

        for source, html in (("tree", from_tree), ("index", without_tree)):
            with self.subTest(source=source):
                self.assertIn('<td class="code">evil()</td>', html)
                self.assertNotIn('<td class="code">fine()</td>', html)

    def test_staged_diff_starts_from_the_head_the_page_names(self) -> None:
        write(self._path("app.py"), b"start(1)\n")
        git(self.repo, "add", "app.py")
        git(self.repo, "commit", "-m", "parent")
        parent = git(self.repo, "rev-parse", "HEAD")
        write(self._path("app.py"), b"start(2)\n")
        git(self.repo, "commit", "-am", "tip")
        write(self._path("app.py"), b"start(3)\n")
        git(self.repo, "add", "app.py")

        with self._after_the_index_is_read(
            lambda: git(self.repo, "update-ref", "HEAD", parent)
        ):
            html = self._render("main", [])

        head = re.search(r"<dt>HEAD</dt><dd>([0-9a-f]+)</dd>", html)
        self.assertIsNotNone(head)
        held = git(self.repo, "show", f"{head[1]}:app.py")
        self.assertIn(f'<td class="sign">-</td><td class="code">{held}</td>', html)
        self.assertIn(f'<code class="sha">{head[1]}</code>', html)

    def test_a_base_on_a_branch_without_commits_lists_only_staged_files(self) -> None:
        git(self.repo, "symbolic-ref", "HEAD", "refs/heads/unborn")

        html = self._render("main", [])

        self.assertEqual(
            entries(html, "staged"), [("added", "app.py", []), ("added", "lib.py", [])]
        )
        self.assertNotIn("commit-1", html)

    def test_locked_index_is_an_error_not_a_conflict(self) -> None:
        write(self._path(".git", "index.lock"), b"")

        with self.assertRaisesRegex(ReviewError, "git write-tree failed: .*index.lock"):
            self._render(None, [])

    def test_conflicted_file_is_named_in_the_warnings(self) -> None:
        git(self.repo, "checkout", "-f", "main")
        write(self._path("app.py"), b"print('main')\n")
        git(self.repo, "commit", "-am", "main")
        with self.assertRaises(subprocess.CalledProcessError):
            git(self.repo, "merge", "feature")
        write(self._path("other.txt"), b"other\n")
        git(self.repo, "add", "other.txt")

        html = self._render(None, [])

        self.assertIn(
            "<li>Index entry app.py is unmerged: its changes are not shown.</li>", html
        )
        self.assertEqual(entries(html, "staged"), [("added", "other.txt", [])])


if __name__ == "__main__":
    unittest.main()
