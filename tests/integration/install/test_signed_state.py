from __future__ import annotations

import shutil
import unittest
from itertools import product
from pathlib import Path
from unittest.mock import patch

from tests.integration.install._signed_state import MAKEFILE, SWITCHES, SignedStateCase
from tests.support.git_sandbox import git
from tests.support.gpg_sandbox import SignedHistory, make_key, needs_gpg


@needs_gpg
class SignedStateTests(SignedStateCase):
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

        lines = (
            ("clone", "tool"),
            ("clone", "--clone-mode", "shallow", "tool"),
            ("install", "tool"),
            ("update", "tool"),
        )
        for argv, switches in product(lines, SWITCHES):
            if argv[0] == "clone" and "--silent" in switches:
                continue
            for attempt in ("first", "second"):
                with self.subTest(argv=argv, switches=switches, attempt=attempt):
                    code, out, err = self.pkgmgr(*argv, *switches, typed="y\ny\n")

                    self.assertEqual(code, 1)
                    self.assertIn("signed version is missing", err)
                    self.assertNotIn("[y/N]", out)
                    self.assertFalse(self.tool.exists())
                    self.assertFalse(self.installed.exists())

    def test_without_a_signed_state_a_checkout_stays_as_it_is(self) -> None:
        before = self._unsigned_checkout()

        for command, switches in product(("pull", "update", "install"), SWITCHES):
            if command == "pull" and "--silent" in switches:
                continue
            with self.subTest(command=command, switches=switches):
                code, out, err = self.pkgmgr(command, "tool", *switches, typed="y\ny\n")

                self.assertEqual((code, self._head()), (1, before))
                self.assertIn("signed version is missing", out + err)
                self.assertNotIn("[y/N]", out)
                self.assertFalse(self.installed.exists())

    def test_a_value_that_looks_like_a_dry_run_brings_nothing_in(self) -> None:
        before = self._unsigned_checkout()

        for option, asked in product(
            ("-X", "--strategy-option", "--shallow-since", "--strat", "-qX"),
            (("--dry-run",), ("--dry-run", "--no-dry-run", "-X", "--dry-run")),
        ):
            with self.subTest(option=option, asked=asked):
                self.pkgmgr("pull", "tool", "-a", option, *asked)

                self.assertEqual(self._head(), before)

    def test_a_checkout_nobody_can_judge_is_not_installed(self) -> None:
        stranger, _ = make_key(self.keyring, "stranger")
        self.owner.commit("start", stranger)
        self._publish()
        git(str(self.root), "clone", "https://github.com/me/tool.git", str(self.tool))
        git(str(self.root), "config", "--global", "gpg.program", "/nonexistent/gpg")

        for place in ("no gpg", "no git repository"):
            for switches in SWITCHES:
                with self.subTest(place=place, switches=switches):
                    code, out, _ = self.pkgmgr(
                        "install", "tool", *switches, typed="y\ny\n"
                    )

                    self.assertEqual((code, self.installed.exists()), (1, False))
                    self.assertNotIn("[y/N]", out)
                    self.installed.unlink(missing_ok=True)
            shutil.rmtree(self.tool / ".git", ignore_errors=True)

    def test_a_missing_signed_state_shows_after_the_system_update(self) -> None:
        self.owner.commit("start")
        self._publish()

        with patch("pkgmgr.actions.update.manager.SystemUpdater") as updater:
            code, _, _ = self.pkgmgr("update", "tool", "--silent", "--system")

        self.assertEqual(code, 1)
        updater.return_value.run.assert_called_once_with(preview=False)

    def test_a_missing_signed_state_does_not_stop_the_others(self) -> None:
        self.owner.commit("start")
        self._publish()
        other = self.add("other")
        self.serve("other")
        other["verified"] = None

        code, _, err = self.pkgmgr("clone", "tool", "other")

        self.assertEqual(code, 1)
        self.assertIn("signed version is missing", err)
        self.assertFalse(self.tool.exists())
        self.assertTrue(self.tool.with_name("other").exists())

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

    def test_no_argument_of_a_pull_brings_in_what_is_not_signed(self) -> None:
        self._release()
        self.pkgmgr("clone", "tool")
        released = self._head()
        self.owner.commit("later")
        self._publish()

        for extra in (
            ("-fu", "origin", "main:main"),
            ("--no-rebase", "-qa"),
            ("--no-rebase", "--appen"),
            ("--ff", "-qa"),
        ):
            with self.subTest(extra=extra):
                self.pkgmgr("pull", "tool", "-a", *extra)

                self.assertEqual(self._head(), released)
                self.assertEqual(git(str(self.tool), "status", "--porcelain"), "")

    def test_a_folder_inside_another_repository_is_not_judged_by_it(self) -> None:
        shutil.rmtree(self.base, ignore_errors=True)
        signed = SignedHistory(str(self.base))
        signed.commit("parent", self.key)
        self.tool.mkdir(parents=True)
        (self.tool / "Makefile").write_text(MAKEFILE, encoding="utf-8")
        (self.tool / "state").write_text("nobody signed this", encoding="utf-8")

        for command, switches in product(("install", "update"), SWITCHES):
            with self.subTest(command=command, switches=switches):
                code, _, _ = self.pkgmgr(command, "tool", *switches, typed="y\ny\n")

                self.assertEqual((code, self.installed.exists()), (1, False))
                self.installed.unlink(missing_ok=True)

    def test_a_replaced_commit_is_not_checked_out(self) -> None:
        released = self._release()
        repo = self.owner.repo
        git(repo, "checkout", "--detach", released)
        Path(repo, "state").write_text("nobody signed this", encoding="utf-8")
        git(repo, "commit", "-am", "other")
        git(repo, "replace", released, "HEAD")
        git(repo, "push", "origin", "refs/replace/*:refs/replace/*")
        fetched = "remote.origin.fetch=+refs/replace/*:refs/replace/*"

        code, _, err = self.pkgmgr("clone", "tool", "-a", "-c", fetched)

        self.assertEqual((code, self.tool.exists()), (1, False))
        self.assertIn("refs/replace", err)

    def test_without_gpg_a_silent_run_ends_with_an_error(self) -> None:
        self._release()
        git(str(self.root), "config", "--global", "gpg.program", "/nonexistent/gpg")

        for command, there, switches in product(
            ("install", "update"), (False, True), SWITCHES
        ):
            with self.subTest(command=command, there=there, switches=switches):
                shutil.rmtree(self.tool, ignore_errors=True)
                if there:
                    address = "https://github.com/me/tool.git"
                    git(str(self.root), "clone", address, str(self.tool))

                code, _, _ = self.pkgmgr(command, "tool", *switches, typed="y\ny\n")

                self.assertEqual((code, self.installed.exists()), (1, False))

    def test_an_option_without_its_value_checks_nothing_out(self) -> None:
        released = self._release()
        marker = self._spy()
        self.owner.commit("later")
        self._publish()

        for extra in (("--template",), ("-o",), ("--checkout", "--template")):
            with self.subTest(extra=extra):
                shutil.rmtree(self.tool, ignore_errors=True)

                code, _, _ = self.pkgmgr("clone", "tool", "-a", *extra)

                self.assertEqual((code, self._head()), (0, released))
                self.assertFalse(marker.exists())


if __name__ == "__main__":
    unittest.main()
