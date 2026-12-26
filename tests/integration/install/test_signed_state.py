from __future__ import annotations

import os
import shutil
import unittest
from pathlib import Path
from unittest.mock import patch

from tests.support.git_sandbox import AUTHOR, git
from tests.support.gpg_sandbox import SignedHistory, gpg_home, make_key, needs_gpg
from tests.support.mirrors import MirrorCase

MAKEFILE = "install:\n\tcat state >> $(HOME)/installed\n"


@needs_gpg
class SignedStateTests(MirrorCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.keyring = gpg_home(cls.addClassCleanup)
        cls.key, _ = make_key(cls.keyring, "owner")

    def setUp(self) -> None:
        super().setUp()
        environ = patch.dict(os.environ, {**AUTHOR, "GNUPGHOME": self.keyring})
        environ.start()
        self.addCleanup(environ.stop)
        rewrite = f"url.file://{self.root}/remotes/.insteadOf"
        git(str(self.root), "config", "--global", rewrite, "https://github.com/")
        self.entry = self.add("tool")
        self.entry["verified"] = {"gpg_keys": [self.key]}
        self.serve("tool")
        self.owner = SignedHistory(str(self.root / "owner"))
        remote = str(self.root / "remotes" / "me" / "tool.git")
        git(self.owner.repo, "remote", "add", "origin", remote)
        Path(self.owner.repo, "Makefile").write_text(MAKEFILE, encoding="utf-8")
        self.tool = self.base / "github.com" / "me" / "tool"
        self.installed = self.root / "home" / "installed"

    def _publish(self) -> None:
        git(self.owner.repo, "push", "--force", "origin", "main")
        git(self.owner.repo, "push", "--force", "origin", "--tags")

    def _release(self) -> str:
        """
        Returns:
            The hash of a merge with the signed tag v1.0.0, below which the owner
            signed nothing.
        """
        self.owner.commit("start")
        merged = self.owner.merge("feature")
        self.owner.tag("v1.0.0", self.key)
        self._publish()
        return merged

    def _head(self) -> str:
        return git(str(self.tool), "rev-parse", "HEAD")

    def _again(self, *argv: str) -> tuple[int, str, str]:
        shutil.rmtree(self.tool, ignore_errors=True)
        return self.pkgmgr(*argv)

    def _refresh_to(self, commit: str) -> str:
        """
        Args:
            commit: where the checkout has to be after `pull` and after `update`.

        Returns:
            What `pull` printed.
        """
        said = []
        for command in ("pull", "update"):
            code, out, _ = self.pkgmgr(command, "tool")
            self.assertEqual((code, self._head()), (0, commit), out)
            said.append(out)
        return said[0]

    def _spy(self) -> Path:
        """
        Returns:
            The file that appears when git checks out a commit whose attributes
            ask for the filter `spy`.
        """
        marker = self.root / "smudged"
        smudge = f"touch {marker}; cat"
        git(str(self.root), "config", "--global", "filter.spy.smudge", smudge)
        attributes = Path(self.owner.repo, ".gitattributes")
        attributes.write_text("* filter=spy\n", encoding="utf-8")
        return marker

    def test_all_four_commands_agree(self) -> None:
        released = self._release()
        self.owner.merge("later")
        self._publish()

        for argv in (
            ("clone", "tool"),
            ("clone", "--clone-mode", "shallow", "tool"),
            ("clone", "tool", "-a", "--depth", "1"),
            ("install", "tool"),
            ("install", "--clone-mode", "shallow", "tool"),
            ("update", "tool", "--silent"),
        ):
            with self.subTest(argv=argv):
                code, out, err = self._again(*argv)

                self.assertEqual((code, self._head()), (0, released), out + err)
                self.assertIn("v1.0.0", out)
                self.assertIn("1 newer commit ", out)
                self.assertNotIn("[y/N]", out)
                self.assertEqual(git(str(self.tool), "status", "--porcelain"), "")
                self.assertEqual(
                    git(str(self.tool), "branch", "--show-current"), "main"
                )
        git(str(self.tool), "reset", "--hard", "HEAD~1")
        code, out, _ = self.pkgmgr("pull", "tool")
        self.assertEqual((code, self._head()), (0, released), out)
        self.assertIn("1 newer commit ", out)

    def test_only_the_signed_state_is_installed(self) -> None:
        self._release()
        self.owner.commit("later")
        self._publish()

        for command in ("install", "update"):
            with self.subTest(command=command):
                self.assertEqual(self._again(command, "tool")[0], 0)

                self.assertEqual(self.installed.read_text("utf-8"), "feature\n")
                self.installed.unlink()

    def test_the_next_signed_version_arrives_in_a_checkout(self) -> None:
        self._release()
        self.pkgmgr("clone", "tool")
        self.owner.merge("second")
        self._publish()

        code, out, _ = self.pkgmgr("pull", "tool")
        self.assertEqual(code, 0, out)
        self.assertIn("already", out)
        self.owner.tag("v1.1.0", self.key)
        self._publish()
        second = git(self.owner.repo, "rev-parse", "HEAD")

        self.assertIn("v1.1.0", self._refresh_to(second))

    def test_without_a_signed_state_nothing_is_installed(self) -> None:
        self.owner.commit("start")
        self.owner.merge("feature", self.key)
        self._publish()

        for argv in (
            ("clone", "tool"),
            ("clone", "--clone-mode", "shallow", "tool"),
            ("install", "tool"),
            ("update", "tool"),
        ):
            for attempt in ("first", "second"):
                with self.subTest(argv=argv, attempt=attempt):
                    code, out, err = self.pkgmgr(*argv, typed="y\ny\n")

                    self.assertEqual(code, 1)
                    self.assertIn("signed version is missing", err)
                    self.assertNotIn("[y/N]", out)
                    self.assertFalse(self.tool.exists())
                    self.assertFalse(self.installed.exists())
        self.assertEqual(self.pkgmgr("install", "tool", "--silent")[0], 0)
        self.assertFalse(self.installed.exists())

    def test_nothing_of_a_newer_commit_is_checked_out(self) -> None:
        self._release()
        marker = self._spy()
        self.owner.commit("later")
        self._publish()

        for command in ("clone", "install", "update"):
            with self.subTest(command=command):
                self.assertEqual(self._again(command, "tool")[0], 0)
                self.assertFalse(marker.exists())
        self.assertEqual(self._again("clone", "tool", "--no-verification")[0], 0)
        self.assertTrue(marker.exists())

    def test_a_newer_checkout_stays(self) -> None:
        released = self._release()
        newer = self.owner.merge("later")
        self._publish()
        self.pkgmgr("clone", "tool", "--no-verification")

        for command, code in (("pull", 0), ("update", 1), ("install", 1)):
            with self.subTest(command=command):
                answer = self.pkgmgr(command, "tool", typed="n\n")

                self.assertEqual((answer[0], self._head()), (code, newer), answer[1])
                self.assertIn(f"v1.0.0 ({released[:10]})", answer[1])
                self.assertFalse(self.installed.exists())
        self.assertIn("1 newer commit.", answer[1])
        self.assertIn("next signed version", answer[1])

    def test_a_newer_checkout_is_installed_after_a_yes_or_without_the_check(
        self,
    ) -> None:
        self._release()
        self.owner.commit("later")
        self._publish()
        self.pkgmgr("clone", "tool", "--no-verification")

        for extra, typed, installed in (
            (("--silent",), "y\n", False),
            ((), "y\n", True),
            (("--no-verification",), "", True),
        ):
            with self.subTest(extra=extra):
                answer = self.pkgmgr("install", "tool", *extra, typed=typed)

                self.assertEqual(answer[0], 0, answer[1])
                self.assertEqual(self.installed.exists(), installed)
                self.installed.unlink(missing_ok=True)

    def test_without_gpg_nothing_is_installed_and_the_output_says_why(self) -> None:
        self._release()
        self.pkgmgr("clone", "tool")
        git(str(self.root), "config", "--global", "gpg.program", "/nonexistent/gpg")

        code, out, _ = self.pkgmgr("install", "tool", typed="n\n")

        self.assertEqual((code, self.installed.exists()), (1, False))
        self.assertIn("Verification failed for tool", out)
        self.assertIn("/nonexistent/gpg", out)
        self.assertNotIn("unexpected error", out)
        code, _, err = self._again("install", "tool")
        self.assertEqual((code, self.installed.exists()), (1, False))
        self.assertIn("/nonexistent/gpg", err)
        self.assertFalse(self.tool.exists())

    def test_a_server_that_goes_back_changes_nothing(self) -> None:
        self._release()
        self.owner.commit("second", self.key)
        self._publish()
        self.pkgmgr("clone", "tool")
        second = self._head()
        git(self.owner.repo, "reset", "--hard", "v1.0.0")
        self._publish()

        self._refresh_to(second)

    def test_an_old_shallow_checkout_finds_the_state_below_it(self) -> None:
        self._release()
        newer = self.owner.merge("later")
        self._publish()
        shallow = ("clone", "--clone-mode", "shallow", "--no-verification", "tool")
        self.assertEqual(self.pkgmgr(*shallow)[0], 0)
        self.assertEqual(git(str(self.tool), "rev-list", "--count", "HEAD"), "1")

        code, out, _ = self.pkgmgr("pull", "tool")

        self.assertEqual((code, self._head()), (0, newer), out)
        self.assertIn("already has the newest signed state, v1.0.0", out)

    def test_a_pull_without_a_signed_state_asks_as_before(self) -> None:
        self.owner.commit("start")
        self._publish()
        self.pkgmgr("clone", "tool", "--no-verification")
        before = self._head()
        pushed = self.owner.commit("later")
        self._publish()

        code, out, _ = self.pkgmgr("pull", "tool", typed="n\n")
        self.assertEqual((code, self._head()), (1, before))
        self.assertIn("signed version is missing", out)
        self.assertEqual(self.pkgmgr("update", "tool", "--silent")[0], 0)
        self.assertEqual(self._head(), before)
        self.assertEqual(self.pkgmgr("pull", "tool", typed="y\n")[0], 0)
        self.assertEqual(self._head(), pushed)

    def test_other_pins_keep_their_meaning(self) -> None:
        self._release()
        newest = self.owner.commit("later")
        self._publish()

        for verified, typed, code in (
            (None, "", 0),
            ({"commit": newest}, "", 0),
            ({"commit": "0" * 40, "gpg_keys": [self.key]}, "n\n", 1),
            ({"commit": newest, "gpg_keys": [self.key]}, "n\n", 1),
        ):
            for command in ("clone", "install"):
                with self.subTest(verified=verified, command=command):
                    self.entry["verified"] = verified
                    shutil.rmtree(self.tool, ignore_errors=True)

                    answer = self.pkgmgr(command, "tool", typed=typed)

                    self.assertEqual((answer[0], self._head()), (code, newest))
                    self.assertEqual(answer[1].count("[y/N]"), code)

    def test_a_rebase_does_not_bring_back_what_the_server_dropped(self) -> None:
        self._release()
        self.owner.commit("dropped")
        self._publish()
        self.pkgmgr("clone", "tool", "--no-verification")
        git(str(self.tool), "commit", "--allow-empty", "-m", "own")
        own = self._head()
        git(self.owner.repo, "reset", "--hard", "v1.0.0")
        self.owner.commit("kept", self.key)
        self.owner.commit("unsigned")
        self._publish()

        code, out, _ = self.pkgmgr("pull", "tool", "-a", "--rebase")

        self.assertEqual((code, self._head()), (1, own))
        self.assertIn("The server dropped 1 commit(s)", out)


if __name__ == "__main__":
    unittest.main()
