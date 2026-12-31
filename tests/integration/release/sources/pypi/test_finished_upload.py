from __future__ import annotations

import os
import shlex
import unittest
from pathlib import Path
from typing import NamedTuple
from unittest.mock import patch

from pkgmgr.actions.publish import PublishError
from tests.integration.release._case import PYPI, PullRequestCase, git

OTHER = "https://pypi.org/project/other/"
THEIRS = "theirs.txt"
WOULD_UPLOAD = "Would build v0.0.1 and upload it to proj on pypi.org."


class Upload(NamedTuple):
    """
    Attributes:
        project: where the package goes.
        tag: the version that it has to be.
        commit: the commit whose files it is built from.
        files: the files that the build sees.
        branch: the branch that is checked out meanwhile.
    """

    project: str
    tag: str
    commit: str
    files: list[str]
    branch: str


class FinishedUploadTests(PullRequestCase):
    def setUp(self) -> None:
        super().setUp()
        self.taken: list[Upload] = []
        self.fails = False
        self.assertEqual(self.prepare()[0], 0)
        upload = patch("pkgmgr.actions.publish.workflow._upload", self._take)
        upload.start()
        self.addCleanup(upload.stop)

    def _take(self, target, tag: str, source: str, *_settings: object) -> None:
        if self.fails:
            raise PublishError("the server said no")
        files = sorted(name for name in os.listdir(source) if name != ".git")
        commit = git(source, "rev-parse", "HEAD")
        upload = Upload(target.project, tag, commit, files, self.branch())
        self.taken.append(upload)

    def _merge(self, theirs: dict[str, str]) -> tuple[str, str]:
        """
        Args:
            theirs: files that the main branch got while the release was tested on a
                branch of its own.

        Returns:
            The tested tip of that branch, which is merged, and its tree.
        """
        self.commit()
        tip = git(self.repo, "rev-parse", "HEAD")
        git(self.repo, "switch", "-q", "main")
        for name, text in theirs.items():
            Path(self.repo, name).write_text(text, encoding="utf-8")
        git(self.repo, "add", *theirs)
        git(self.repo, "commit", "-q", "-S", "-m", "theirs")
        merge = ("merge", "-q", "--no-ff", "-X", "ours", "-S", "-m", "Merge", "feat")
        git(self.repo, *merge)
        git(self.canonical, "fetch", "-q", self.repo, "main:main")
        return tip, git(self.repo, "rev-parse", f"{tip}^{{tree}}")

    def _checkout(self) -> tuple[object, ...]:
        files = {
            path.name: path.read_bytes()
            for path in Path(self.repo).iterdir()
            if path.is_file()
        }
        return self.branch(), *self.left_behind()[:2], files

    def test_the_files_of_the_tested_tip_go_out_and_the_checkout_stays(self) -> None:
        tip, tree = self._merge({THEIRS: "untested", "MIRRORS": f"pypi {OTHER}\n"})
        Path(self.repo, "notes").write_text("mine", encoding="utf-8")
        before = self._checkout()

        code, out = self.finish("--expect-tree", tree)

        self.assertEqual(code, 0, out)
        files = git(self.repo, "ls-tree", "--name-only", tip).splitlines()
        self.assertNotIn(THEIRS, files)
        upload = Upload("proj", "v0.0.1", tip, sorted(files), "main")
        self.assertEqual(self.taken, [upload])
        self.assertEqual(self._checkout(), before)

    def test_a_preview_names_the_version_and_the_project_of_the_tip(self) -> None:
        _, tree = self._merge({"MIRRORS": f"pypi {OTHER}\n"})
        for options, asks in (((), False), (("--all",), True)):
            with self.subTest(options=options):
                code, out = self.finish("--preview", "--expect-tree", tree, *options)

                self.assertEqual((code, self.taken), (0, []), out)
                self.assertIn(WOULD_UPLOAD, out)
                self.assertEqual("Would ask: Build" in out, asks)
                self.assertNotIn("No version tag", out)
                self.assert_not_released()

    def test_a_preview_of_a_new_version_names_it_and_its_project(self) -> None:
        git(self.repo, "reset", "-q", "--hard")

        code, out = self.pkgmgr("release", "minor", "-m", "Fix", "--preview")

        self.assertEqual((code, self.taken), (0, []), out)
        self.assertIn(WOULD_UPLOAD.replace("v0.0.1", "v0.1.0"), out)
        self.assertNotIn("No version tag", out)

    def test_a_tip_that_names_no_project_uploads_nothing(self) -> None:
        git(self.repo, "rm", "-q", "MIRRORS")
        _, tree = self._merge({"MIRRORS": f"pypi {PYPI}\n"})

        code, out = self.finish("--expect-tree", tree)

        self.assertEqual((code, self.taken), (0, []), out)

    def test_without_publishing_nothing_goes_out(self) -> None:
        _, tree = self._merge({THEIRS: "untested"})

        code, out = self.finish("--expect-tree", tree, "--no-publish")

        self.assertEqual((code, self.taken), (0, []), out)

    def test_an_unclear_mirrors_file_of_the_tip_stops_before_the_tag(self) -> None:
        mirrors = Path(self.repo, "MIRRORS")
        mirrors.write_text(f"one {PYPI}\ntwo {OTHER}\n", encoding="utf-8")
        git(self.repo, "add", "MIRRORS")
        tip, tree = self._merge({"MIRRORS": f"pypi {PYPI}\n"})

        code, out = self.finish("--expect-tree", tree)

        self.assertEqual((code, self.taken), (1, []), out)
        self.assertIn(f"MIRRORS in {tip} names several PyPI projects", out)
        self.assert_not_released()

    def test_a_mirrors_file_that_no_upload_fits_is_corrected_before_the_tag(
        self,
    ) -> None:
        mirrors = Path(self.repo, "MIRRORS")
        self.commit()
        for text, said in (
            (
                f"pypi {OTHER}\n",
                "names the PyPI project other, and pyproject.toml proj",
            ),
            (f"one {PYPI}\ntwo {OTHER}\n", "names several PyPI projects"),
        ):
            with self.subTest(said=said):
                mirrors.write_text(text, encoding="utf-8")
                git(self.repo, "commit", "-q", "-S", "-a", "--amend", "--no-edit")
                git(self.repo, "push", "-q", "--force", "origin", "feat")
                self.land("feat", "main", "feat")

                code, out = self.finish()

                self.assertEqual((code, self.taken), (1, []), out)
                self.assertIn(said, out)
                self.assertIn("Correct that through a pull request", out)
                self.assert_not_released()
                git(self.repo, "switch", "-q", "feat")

        mirrors.write_text(f"pypi {PYPI}\n", encoding="utf-8")
        git(self.repo, "add", "MIRRORS")
        self.commit()
        corrected = self.merge()
        code, out = self.finish()

        self.assertEqual(
            (code, [up.commit for up in self.taken]), (0, [corrected]), out
        )

    def test_an_unclear_mirrors_file_beside_the_tip_stops_nothing(self) -> None:
        unclear = f"one {PYPI}\ntwo {OTHER}\n"
        tip, tree = self._merge({"MIRRORS": unclear})

        code, out = self.finish("--expect-tree", tree)

        self.assertEqual((code, [up.commit for up in self.taken]), (0, [tip]), out)

    def test_in_bulk_the_project_of_the_tip_needs_a_yes(self) -> None:
        tip, tree = self._merge({THEIRS: "untested"})
        finish = ("--expect-tree", tree, "--all", "--force")

        code, out = self.finish(*finish, typed="n\n")

        self.assertEqual((code, self.taken), (1, []), out)
        self.assertIn("proj on pypi.org", out)

        git(self.canonical, "tag", "-d", "latest")
        code, out = self.finish(*finish, typed="y\n")

        self.assertEqual([upload.commit for upload in self.taken], [tip], out)

    def test_a_higher_tag_that_only_the_checkout_has_keeps_nothing_back(self) -> None:
        self.commit()
        main = self.merge()
        git(self.repo, "pull", "-q", "--ff-only")
        git(self.repo, "tag", "-a", "-m", "mine", "v9.0.0")

        code, out = self.finish()

        self.assertEqual(code, 0, out)
        self.assertEqual([(up.tag, up.commit) for up in self.taken], [("v0.0.1", main)])

    def test_only_a_mirrors_file_that_is_part_of_the_tag_names_a_project(self) -> None:
        git(self.repo, "rm", "-q", "MIRRORS")
        self.commit()
        self.merge()
        Path(self.repo, "MIRRORS").write_text(f"pypi {OTHER}\n", encoding="utf-8")

        code, out = self.finish()

        self.assertEqual((code, self.taken), (0, []), out)

    def test_after_a_failed_upload_the_printed_commands_do_it(self) -> None:
        tip, tree = self._merge({THEIRS: "untested"})
        self.fails = True

        code, out = self.finish("--expect-tree", tree)

        switch = f"'git -C {self.repo} switch --detach v0.0.1' and 'pkgmgr publish'"
        self.assertEqual((code, self.branch()), (1, "main"), out)
        self.assertIn(f"Repeat that with {switch} in {self.repo}", out)

        self.fails = False
        git(self.repo, "switch", "-q", "--detach", "v0.0.1")
        code, out = self.pkgmgr("publish")

        self.assertEqual([upload.commit for upload in self.taken], [tip], out)

    def _repeat_the_upload(self, *options: str) -> tuple[str, str]:
        """
        Args:
            options: further options of the release whose upload fails.

        Returns:
            The last command that its output names, and the version that it uploads.
        """
        self.taken.clear()
        self.fails = True
        code, out = self.finish(*options)
        self.assertEqual(code, 1, out)
        self.fails = False
        said = out.partition("Repeat that with '")[2].partition(f"' in {self.repo}")[0]
        switch, both, again = said.rpartition("' and '")
        if both:
            git(self.repo, *shlex.split(switch)[3:])

        code, out = self.pkgmgr(*shlex.split(again)[1:])

        self.assertEqual((code, len(self.taken)), (0, 1), out)
        return again, self.taken[0].tag

    def test_the_printed_command_names_the_version_beside_a_higher_tag(self) -> None:
        self.commit()
        self.merge()
        git(self.repo, "pull", "-q", "--ff-only")
        git(self.repo, "tag", "-a", "-m", "mine", "v9.0.0")

        named = ("pkgmgr publish --release v0.0.1", "v0.0.1")
        self.assertEqual(self._repeat_the_upload(), named)

    def test_the_printed_commands_name_a_tip_beside_a_higher_tag(self) -> None:
        tip, tree = self._merge({THEIRS: "untested"})
        git(self.repo, "tag", "-a", "-m", "mine", "v9.0.0", tip)

        named = ("pkgmgr publish --release v0.0.1", "v0.0.1")
        self.assertEqual(self._repeat_the_upload("--expect-tree", tree), named)


if __name__ == "__main__":
    unittest.main()
