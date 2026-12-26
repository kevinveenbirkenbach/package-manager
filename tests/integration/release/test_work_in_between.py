from __future__ import annotations

import os
import re
import unittest
from collections.abc import Callable
from functools import partial
from pathlib import Path
from unittest.mock import patch

from pkgmgr.actions.release.closing import Released
from pkgmgr.actions.release.files import changelog_md
from pkgmgr.core.git.commands import fetch
from tests.integration.release._case import (
    DYNAMIC,
    PYPROJECT,
    TAG,
    TAGGED,
    ReleaseCase,
    git,
)
from tests.support.programs import patch_in

FIX = ("release", "patch", "-m", "Fix", "--force", "--no-publish")
FULL = OSError(28, "No space left on device")
THEIRS = "keywords = []\n"
STAGE = (
    "cp pyproject.toml kept",
    "echo 'keywords = []' >> pyproject.toml",
    "git add pyproject.toml",
    "mv kept pyproject.toml",
)


class WorkInBetweenTests(ReleaseCase):
    def _text(self, name: str) -> str:
        return Path(self.repo, name).read_text(encoding="utf-8")

    def _append(self, name: str, text: str) -> None:
        Path(self.repo, name).write_text(f"{self._text(name)}{text}", encoding="utf-8")

    def _stage_theirs(self) -> None:
        before = self._text("pyproject.toml")
        self._append("pyproject.toml", THEIRS)
        git(self.repo, "add", "pyproject.toml")
        Path(self.repo, "pyproject.toml").write_text(before, encoding="utf-8")

    def _release_failing_at(self, step: str, theirs: Callable[[], None]) -> str:
        """
        Args:
            step: the function that writes one of the files.
            theirs: what somebody else does right before that.

        Returns:
            What the release prints that stops there.
        """

        def fail(*_args: object, preview: bool) -> None:
            if not preview:
                theirs()
                raise FULL

        with patch(f"pkgmgr.actions.release.workflow.{step}", fail):
            code, out = self.pkgmgr(*FIX)
        self.assertEqual(code, 1, out)
        return out

    def test_an_edit_between_two_files_is_kept(self) -> None:
        before = self.left_behind()
        for named, step in (
            ("CHANGELOG.md", "update_flake_version"),
            ("pyproject.toml", "update_flake_version"),
            ("pyproject.toml", "update_pyproject_version"),
        ):
            with self.subTest(named=named, step=step):
                out = self._release_failing_at(
                    step, partial(self._append, named, "mine\n")
                )

                status = git(self.repo, "status", "--porcelain")
                self.assertEqual(status, f"M {named}", out)
                self.assertTrue(self._text(named).endswith("mine\n"))
                self.assertIn(f"{named}: that changed", out)
                self.assertEqual(self.run_printed(out, "y\n"), 0)
                self.assertEqual(self.left_behind(), before)

    def _release_with_a_slow_lint(self, theirs: Callable[[], None]) -> str:
        """
        Args:
            theirs: what somebody else does while the changelog is checked, right
                before the release writes its first file.

        Returns:
            What the release prints that stops because of it.
        """
        findings = changelog_md._findings_for
        calls: list[str] = []

        def slow(*args: str) -> list[str]:
            found = findings(*args)
            calls.append(args[0])
            if len(calls) == 2:
                theirs()
            return found

        with patch.object(changelog_md, "_findings_for", slow):
            code, out = self.pkgmgr(*FIX)
        self.assertEqual((code, self._tip(self.canonical, TAG)), (1, ""), out)
        return out

    def test_an_edit_while_the_changelog_is_checked_stops_the_release(self) -> None:
        before = self.left_behind()
        for named in ("CHANGELOG.md", "pyproject.toml"):
            with self.subTest(named=named):
                theirs = partial(self._append, named, THEIRS)

                out = self._release_with_a_slow_lint(theirs)

                self.assertIn(f"Somebody changed {named}", out)
                self.assertTrue(self._text(named).endswith(THEIRS))
                self.assertNotIn("0.0.1", self._text(named))
                self.assertEqual(self.run_printed(out, "y\n"), 0)
                self.assertEqual(self.left_behind(), before)

    def test_a_version_module_that_appears_meanwhile_is_not_written(self) -> None:
        version = '__version__ = "0.0.0"\n'
        Path(self.repo, "pyproject.toml").write_text(DYNAMIC, encoding="utf-8")
        Path(self.repo, "proj").mkdir()
        Path(self.repo, "proj", "__init__.py").write_text(version, encoding="utf-8")
        git(self.repo, "add", "pyproject.toml", "proj")
        git(self.repo, "commit", "-q", "-S", "-m", "module")
        module = Path(self.repo, "proj.py")

        out = self._release_with_a_slow_lint(
            partial(module.write_text, version, encoding="utf-8")
        )

        self.assertIn("Somebody changed proj.py", out)
        self.assertEqual(module.read_text(encoding="utf-8"), version)
        self.assertEqual(git(self.repo, "status", "--porcelain"), "?? proj.py")

    def test_a_file_that_was_replaced_does_not_stop_the_way_back(self) -> None:
        outside = Path(self.root, "outside.md")
        link = f"mv CHANGELOG.md {outside} && ln -s {outside} CHANGELOG.md"
        for replaced in ("rm CHANGELOG.md && mkdir CHANGELOG.md", link):
            with self.subTest(replaced=replaced):
                self.signs_with(replaced, "exit 1")

                code, out = self.pkgmgr(*FIX)

                self.assertEqual((code, self._tip(self.repo, TAG)), (1, ""), out)
                self.assertIn("CHANGELOG.md: that changed", out)
                self.assertIn(f"go on in {self.repo} with", out)
                self.assertEqual(self._text("pyproject.toml"), PYPROJECT)
                git(self.repo, "reset", "-q", "--hard")
        self.assertIn("0.0.1", outside.read_text(encoding="utf-8"))

    def test_a_second_text_that_does_not_fit_leaves_nothing(self) -> None:
        spec = "Name: proj\nVersion: 0.0.0\nRelease: 1\n\n%changelog\n"
        Path(self.repo, "proj.spec").write_text(spec, encoding="utf-8")
        git(self.repo, "add", "proj.spec")
        git(self.repo, "commit", "-q", "-S", "-m", "spec")
        before = self.left_behind()
        self.signs_with("exit 1")
        replace, written = os.replace, []

        def full(new: str, target: str) -> None:
            written.append(target.endswith("proj.spec"))
            if sum(written) == 2:
                raise FULL
            replace(new, target)

        with patch("pkgmgr.actions.release.files.textfile.os.replace", full):
            code, out = self.pkgmgr(*FIX)

        self.assertEqual((code, sum(written)), (1, 2), out)
        self.assert_nothing_left(before, out)

    def _assert_still_staged(self, out: str, before: tuple[str, str, str]) -> None:
        staged = git(self.repo, "show", ":pyproject.toml")
        self.assertIn(THEIRS.strip(), staged, out)
        self.assertEqual(self._text("pyproject.toml"), PYPROJECT)
        self.assertIn("pyproject.toml: that changed", out)
        self.assertEqual(self.run_printed(out, "n\n"), 0)
        self.assertEqual(git(self.repo, "show", ":pyproject.toml"), staged)
        self.assertEqual(self.run_printed(out, "y\n"), 0)
        self.assertEqual(self.left_behind(), before)

    def test_what_somebody_stages_before_the_release_does_stays_staged(self) -> None:
        before = self.left_behind()

        stops = partial(self._release_failing_at, "update_flake_version")
        for stopped in (stops, self._release_with_a_slow_lint):
            with self.subTest(stopped=stopped):
                out = stopped(self._stage_theirs)

                self._assert_still_staged(out, before)

    def test_what_somebody_stages_after_the_release_did_stays_staged(self) -> None:
        before = self.left_behind()
        lock = Path(self.repo, ".git", "index.lock")
        for last in ("true", f"touch {lock}"):
            with self.subTest(last=last):
                self.signs_with(*STAGE, last, "exit 1")

                code, out = self.pkgmgr(*FIX)

                lock.unlink(missing_ok=True)
                self.assertEqual(code, 1, out)
                self._assert_still_staged(out, before)

    def test_a_file_that_somebody_took_out_of_git_stays_out(self) -> None:
        before = self.left_behind()
        self.signs_with("git rm -q --cached CHANGELOG.md", "exit 1")

        code, out = self.pkgmgr(*FIX)

        known = git(self.repo, "ls-files", "CHANGELOG.md")
        self.assertEqual((code, known), (1, ""), out)
        self.assertIn("CHANGELOG.md: that changed", out)
        self.assertEqual(self.run_printed(out, "y\n"), 0)
        self.assertEqual(self.left_behind(), before)

    def test_a_new_changelog_with_staged_work_goes_with_the_command(self) -> None:
        git(self.repo, "rm", "-q", "CHANGELOG.md")
        git(self.repo, "commit", "-q", "-S", "-m", "no changelog")
        before = self.left_behind()
        self.signs_with("echo mine >> CHANGELOG.md", "git add CHANGELOG.md", "exit 1")

        code, out = self.pkgmgr(*FIX)

        self.assertEqual(code, 1, out)
        self.assertIn("mine", git(self.repo, "show", ":CHANGELOG.md"))
        self.assertEqual(self.run_printed(out, "y\n"), 0)
        self.assertEqual(self.left_behind(), before)
        git(self.repo, "config", "--global", "--unset", "gpg.ssh.program")
        self.assert_goes_on(out)

    def test_the_way_back_works_on_the_released_branch_only(self) -> None:
        head = git(self.repo, "rev-parse", "HEAD")
        self.signs_with("git branch theirs", "exit 1")
        code, out = self.pkgmgr(*FIX)
        self.assertEqual(code, 1, out)
        theirs = git(self.repo, "rev-parse", "theirs")
        git(self.repo, "switch", "-q", "theirs")

        self.assertEqual(self.run_printed(out), 0)

        self.assertEqual(self.branch(), "feat")
        self.assertEqual(git(self.repo, "diff", "--stat", head, "feat"), "")
        self.assertEqual(git(self.repo, "rev-parse", "theirs"), theirs)

    def test_a_commit_made_while_closing_is_not_merged(self) -> None:
        late: list[str] = []

        def and_then(*args: object, **kwargs: object) -> None:
            fetch(*args, **kwargs)
            late.append(self._commit("late", None, "-S"))

        with patch_in(
            "pkgmgr.actions.branch.close_branch", "fetch", side_effect=and_then
        ):
            code, out = self.pkgmgr(*FIX, "--close")

        self.assertEqual(code, 1, out)
        merged = git(self.canonical, "log", "--format=%H", "main").split()
        self.assertIn(self._tip(self.canonical, f"{TAG}^{{commit}}"), merged)
        self.assertNotIn(late[0], merged)
        self.assertEqual(self._tip(self.repo, "refs/heads/feat"), late[0])
        self.assertIn(f"'pkgmgr branch close feat' in {self.repo} goes on", out)
        self.assertEqual(self.pkgmgr("branch", "close", "feat", "--force")[0], 0)
        self.assertIn(late[0], git(self.canonical, "log", "--format=%H", "main"))

    def test_a_tag_that_moves_while_closing_brings_nothing_else_along(self) -> None:
        checked = Released.is_checked_out
        tree = "feat^{tree}"

        def and_then(released: Released) -> bool:
            found = checked(released)
            if self._tip(self.canonical, TAG):
                late = git(self.repo, "commit-tree", "-p", "feat", "-m", "late", tree)
                git(self.repo, "tag", "-f", "-a", "-m", "late", "v0.0.1", late)
            return found

        with patch.object(Released, "is_checked_out", and_then):
            code, out = self.pkgmgr(*FIX, "--close")

        self.assertEqual(code, 0, out)
        released = self._tip(self.canonical, TAGGED)
        self.assertNotEqual(self._tip(self.repo, TAGGED), released)
        parents = git(self.canonical, "log", "-1", "--format=%P", "main").split()
        self.assertEqual(parents[-1], released)

    def test_a_branch_that_only_origin_keeps_is_deleted_there(self) -> None:
        git(self.canonical, "config", "receive.denyDeletes", "true")

        code, out = self.pkgmgr(*FIX, "--close")

        self.assertEqual((code, self.branch()), (1, "main"), out)
        self.assertNotIn("pkgmgr branch close", out)
        git(self.canonical, "config", "--unset", "receive.denyDeletes")
        released = self._tip(self.canonical, "refs/heads/feat")
        tree = "feat^{tree}"
        theirs = git(self.canonical, "commit-tree", "-p", "feat", "-m", "more", tree)
        for tip, left in ((theirs, theirs), (released, "")):
            git(self.canonical, "update-ref", "refs/heads/feat", tip)
            self.run_printed(out)
            self.assertEqual(self._tip(self.canonical, "refs/heads/feat"), left)

    def test_a_branch_that_is_behind_on_origin_is_deleted_there(self) -> None:
        self.fork()
        git(self.repo, "config", "--unset-all", "remote.origin.pushurl")
        git(self.canonical, "config", "receive.denyDeletes", "true")
        behind = self._tip(self.canonical, "refs/heads/feat")

        code, out = self.pkgmgr(*FIX, "--close")

        self.assertEqual((code, self.branch()), (1, "main"), out)
        self.assertEqual(self._tip(self.canonical, "refs/heads/feat"), behind)
        git(self.canonical, "config", "--unset", "receive.denyDeletes")
        self.assertEqual(self.run_printed(out), 0)
        self.assertEqual(self._tip(self.canonical, "refs/heads/feat"), "")

    def test_a_branch_that_was_renamed_meanwhile_is_not_deleted(self) -> None:
        def renamed(*_args: object, **_kwargs: object) -> None:
            git(self.repo, "branch", "-m", "feat", "next")
            raise RuntimeError("Could not resolve host")

        with patch_in("pkgmgr.actions.branch.close_branch", "fetch", new=renamed):
            code, out = self.pkgmgr(*FIX, "--close")

        self.assertEqual(code, 1, out)
        released = self._tip(self.canonical, f"{TAG}^{{commit}}")
        self.run_printed(out)
        self.assertEqual(self._tip(self.canonical, "refs/heads/feat"), released)
        self.assertIn("v0.0.1 is not merged", out)
        self.assertEqual(self.pkgmgr("branch", "close", "next", "--force")[0], 0)
        self.assertIn(released, git(self.canonical, "log", "--format=%H", "main"))

    def _printed_retry(self) -> list[str]:
        """
        Returns:
            The command, without the name of the program, that a release with
            --close names after a refused push.
        """
        hook = self.refuse("refs/heads/feat", self.canonical)
        _, out = self.pkgmgr(*FIX, "--close")
        hook.unlink()
        return re.findall(r"'pkgmgr (release --retry[^']*)'", out)[0].split()

    def test_a_printed_retry_names_the_way_on_after_a_new_commit(self) -> None:
        printed = self._printed_retry()
        self._commit("later", None, "-S")

        code, out = self.pkgmgr(*printed)

        self.assertEqual((code, self._tip(self.canonical, TAG)), (1, ""), out)
        self.assertEqual(self.run_printed(out), 0)
        released = self._tip(self.repo, TAG)
        self.assertEqual(self._tip(self.canonical, TAG), released)

    def test_a_printed_retry_closes_no_branch_of_another_release(self) -> None:
        printed = self._printed_retry()
        git(self.repo, "switch", "-q", "-c", "other")
        self._commit("other", None, "-S")
        git(self.repo, "tag", "-a", "-m", "other", "v0.0.2")

        code, out = self.pkgmgr(*printed)

        self.assertEqual((code, self.branch()), (1, "other"), out)
        self.assertEqual(self._tip(self.canonical, "refs/tags/v0.0.2"), "")
        self.assertEqual(self._tip(self.canonical), self.init)


if __name__ == "__main__":
    unittest.main()
