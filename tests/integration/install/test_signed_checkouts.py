from __future__ import annotations

import shutil
import unittest

from tests.integration.install._signed_state import SignedStateCase
from tests.support.git_sandbox import git
from tests.support.gpg_sandbox import needs_gpg


@needs_gpg
class SignedCheckoutTests(SignedStateCase):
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

    def test_a_merge_cannot_lead_a_new_checkout_back(self) -> None:
        newest = self._swap(self._release())
        tip = git(self.owner.repo, "rev-parse", "main")

        for argv, commit in (
            (("clone", "tool"), newest),
            (("clone", "--clone-mode", "shallow", "tool"), newest),
            (("clone", "tool", "-a", "--depth", "2"), newest),
            (("install", "tool"), newest),
            (("update", "tool"), newest),
            (("clone", "tool", "--no-verification"), tip),
            (("install", "tool", "--silent", "--no-verification"), tip),
        ):
            with self.subTest(argv=argv):
                code, out, err = self._again(*argv)

                self.assertEqual((code, self._head()), (0, commit), out + err)
                self.assertIn("v1.1.0", out)

    def test_a_merge_cannot_keep_an_old_checkout_back(self) -> None:
        old = self._release()
        self.pkgmgr("clone", "tool")

        self._refresh_to(self._swap(old))

    def test_a_version_that_lacks_a_merged_one_is_not_taken(self) -> None:
        self._release()
        fix = self.owner.finish_apart("fix", "main", "v1.0.1", self.key)
        self.owner.finish_apart("next", "main", "v1.1.0", self.key)
        self.owner.join("fix")
        self._publish()
        self.pkgmgr("clone", "tool")
        self.owner.join("next")
        self._publish()

        self._stays_at(fix, ("pull", "update"), "lacks commits of v1.0.1")

        for argv in (
            ("clone", "tool"),
            ("clone", "--clone-mode", "shallow", "tool"),
            ("clone", "tool", "--no-verification"),
            ("install", "tool", "--silent", "--no-verification"),
        ):
            with self.subTest(argv=argv):
                code, out, err = self._again(*argv)

                self.assertEqual(code, 1, out)
                self.assertIn("lacks commits of v1.0.1", err)
                self.assertFalse(self.tool.exists())
                self.assertFalse(self.installed.exists())

    def test_a_clone_with_a_part_of_the_history_finds_the_version(self) -> None:
        self._release()
        newest = self.owner.finish_apart("next", "main", "v1.1.0", self.key)
        self.owner.join("next")
        self._publish()

        code, out, err = self.pkgmgr("clone", "tool", "-a", "--depth", "2")

        self.assertEqual((code, self._head()), (0, newest), out + err)

    def test_a_version_beside_a_newer_checkout_is_not_mixed_in(self) -> None:
        self._release()
        self.owner.finish_apart("next", "main", "v1.1.0", self.key)
        newer = self.owner.commit("later")
        self._publish()
        self.pkgmgr("clone", "tool", "--no-verification")
        tip = self.owner.join("next")
        self._publish()

        for rebase in ("false", "true"):
            with self.subTest(rebase=rebase):
                git(str(self.tool), "config", "pull.rebase", rebase)

                code, out, err = self.pkgmgr("pull", "tool")

                self.assertEqual((code, self._head()), (1, newer), out)
                self.assertIn("nothing is merged", out + err)

        code, out, _ = self.pkgmgr("pull", "tool", "--no-verification")
        self.assertEqual((code, self._head()), (0, tip), out)

    def test_an_old_shallow_checkout_finds_the_state_below_it(self) -> None:
        self._release()
        newer = self.owner.merge("later")
        self._publish()
        address = "https://github.com/me/tool.git"
        git(str(self.root), "clone", "--depth", "1", address, str(self.tool))
        self.assertEqual(git(str(self.tool), "rev-list", "--count", "HEAD"), "1")

        code, out, _ = self.pkgmgr("pull", "tool")

        self.assertEqual((code, self._head()), (0, newer), out)
        self.assertIn("already has the newest signed state, v1.0.0", out)

    def test_a_preview_of_a_shallow_checkout_does_not_miss_a_signature(self) -> None:
        self._release()
        self.owner.merge("later")
        self._publish()
        address = "https://github.com/me/tool.git"
        git(str(self.root), "clone", "--depth", "1", address, str(self.tool))

        _, out, err = self.pkgmgr("install", "tool", "--preview", typed="n\n")

        self.assertNotIn("signed version is missing", out + err)
        self.assertIn("shallow", out + err)
        self.assertEqual(git(str(self.tool), "rev-list", "--count", "HEAD"), "1")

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

                    self.assertEqual((answer[0], self.tool.exists()), (code, not code))
                    self.assertEqual(code or self._head(), code or newest)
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
