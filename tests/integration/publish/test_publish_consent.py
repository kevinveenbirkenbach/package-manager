from __future__ import annotations

import unittest
from pathlib import Path

from tests.integration.publish.upload_server import upload_server
from tests.integration.release._case import TAGGED, ReleaseCase, git
from tests.support.cli import context_of, repositories_of, run_cli
from tests.support.git_sandbox import AUTHOR, isolated_root
from tests.support.mirrors import pypi_checkout

NAMES = ("mine", "theirs")


class PublishConsentTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = isolated_root(self, AUTHOR)
        self.repos = repositories_of("acme", *NAMES)
        for name in NAMES:
            pypi_checkout(Path(self.root, "github.com", "acme", name))
        self._choose(0, "https://pypi.org/project/Mine/")
        self.taken = upload_server(self, set())

    def _choose(self, entry: int, url: str) -> None:
        self.repos[entry]["mirrors"] = {"pypi": url}

    def _publish(self, *argv: str, typed: str = "") -> tuple[int, str]:
        self.taken.clear()
        ctx = context_of(self.repos, self.root, self.root)
        code, out, err = run_cli(["publish", *argv], ctx, typed)
        return code, out + err

    def test_a_project_that_only_the_mirrors_file_names_needs_a_yes(self) -> None:
        for argv, typed in (
            (("--all",), "n\n"),
            (("--all",), ""),
            (("--all", "--non-interactive"), "y\n"),
            (("--string", "acme"), "n\n"),
        ):
            with self.subTest(argv=argv, typed=typed):
                code, out = self._publish(*argv, typed=typed)

                self.assertEqual((code, self.taken), (1, ["mine"]), out)
                self.assertIn("pkgmgr mirror merge file config theirs", out)
                self.assertIn("1 of 2 were not published: theirs.", out)
                self.assertNotIn("  pkgmgr publish", out)

        code, out = self._publish("--all", typed="y\n")

        self.assertEqual((code, self.taken), (0, [*NAMES]), out)
        self.assertRegex(out, r"theirs.* on pypi\.org\? \[y/N\]")

    def test_a_project_of_the_config_needs_no_question(self) -> None:
        for url, code in (
            ("https://test.pypi.org/project/theirs/", 1),
            ("https://pypi.org/project/other/", 1),
            ("https://pypi.org/project/theirs/", 0),
        ):
            with self.subTest(url=url):
                self._choose(1, url)

                found, out = self._publish("--all", "--non-interactive")

                self.assertEqual(found, code, out)
                self.assertEqual("theirs" in self.taken, code == 0)

    def test_the_named_repository_and_one_without_a_tag_need_none(self) -> None:
        code, out = self._publish("theirs", "--non-interactive")

        self.assertEqual((code, self.taken), (0, ["theirs"]), out)

        git(f"{self.root}/github.com/acme/theirs", "tag", "-d", "v1.0.0")
        code, out = self._publish("--all", "--non-interactive")

        self.assertEqual((code, self.taken), (0, ["mine"]), out)

    def test_a_preview_names_the_question(self) -> None:
        code, out = self._publish("--all", "--preview")

        self.assertEqual((code, self.taken), (0, []), out)
        self.assertEqual(out.count("[PREVIEW] Would ask:"), 1)


class ReleaseConsentTests(ReleaseCase):
    def _again(self, *argv: str, typed: str | None = None) -> tuple[int, str]:
        self.uploads.clear()
        return self.pkgmgr("release", *argv, "--force", typed=typed)

    def test_a_version_that_is_out_is_published_in_bulk_after_a_yes(self) -> None:
        release = ("release", "patch", "-m", "Fix", "--force", "--no-publish")
        self.assertEqual(self.pkgmgr(*release)[0], 0)
        for stage in ("--retry", "--finish"):
            if stage == "--finish":
                git(self.canonical, "update-ref", "refs/heads/main", TAGGED)
                git(self.repo, "switch", "-q", "main")
            for typed, uploads in ((None, 0), ("n\n", 0), ("y\n", 1)):
                with self.subTest(stage=stage, typed=typed):
                    git(self.canonical, "tag", "-d", "latest")
                    code, out = self._again(stage, "--all", typed=typed)

                    self.assertEqual((code, len(self.uploads)), (1 - uploads, uploads))
                    self.assertIn("proj on pypi.org", out)

        self.assertEqual(self._again("--retry")[0], 0)
        self.assertEqual(len(self.uploads), 1)


if __name__ == "__main__":
    unittest.main()
