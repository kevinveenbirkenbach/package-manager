from __future__ import annotations

import os
import unittest
from pathlib import Path
from unittest.mock import patch

from tests.integration.release._case import PYPROJECT, TAG, TYPED, ReleaseCase, git

FIX = ("release", "patch", "-m", "Fix", "--force", "--no-publish")


class NothingLeftTests(ReleaseCase):
    def test_a_failed_signature_leaves_nothing(self) -> None:
        git(self.repo, "config", "i18n.commitEncoding", "ISO-8859-1")
        umlaut = "printf '\\n\\nGr\\374n\\n' >> \"$1\""
        for ticket in ("", umlaut, "sed -i '1s/^/[ABC-1] /' \"$1\""):
            with self.subTest(ticket=ticket):
                self.hook("commit-msg", ticket)
                before = self.left_behind()
                self.signs_with("exit 1")

                code, out = self.pkgmgr(*FIX)

                self.assertEqual(code, 1, out)
                self.assertEqual(self.left_behind(), before, out)
                self.assertIn("Nothing of this release is left here.", out)

                git(self.repo, "config", "--global", "--unset", "gpg.ssh.program")
                self.assertEqual(self.go_on(out)[0], 0)
                subject = git(self.repo, "log", "-1", "--format=%s")
                self.assertEqual(subject.startswith("[ABC-1]"), "ABC" in ticket)

    def test_a_refused_tag_commit_or_file_leaves_nothing(self) -> None:
        before = self.left_behind()
        for step in ("tag", "commit"):
            with self.subTest(step=step):
                if step == "tag":
                    refusal = Path(self.repo, ".git", f"{TAG}.lock")
                    refusal.touch()
                else:
                    refusal = self.hook("pre-commit", "exit 1")

                code, out = self.pkgmgr(*FIX)

                self.assertEqual(code, 1, out)
                self.assert_nothing_left(before, out)
                refusal.unlink()

        with patch(
            "pkgmgr.actions.release.workflow.update_flake_version",
            side_effect=[None, OSError(28, "No space left on device")],
        ):
            code, out = self.pkgmgr(*FIX)

        self.assertEqual(code, 1, out)
        self.assert_nothing_left(before, out)
        self.assert_goes_on(out)

    def test_a_branch_that_no_command_can_name_is_not_released(self) -> None:
        for name in ("-Cmain", "main\u00a0", "feat\u009b2J"):
            git(self.repo, "update-ref", f"refs/heads/{name}", "HEAD")
            git(self.repo, "symbolic-ref", "HEAD", f"refs/heads/{name}")
            before = self.left_behind()
            for options in (FIX, (*FIX, "--prepare"), ("release", "--retry")):
                with self.subTest(name=name, options=options):
                    code, out = self.pkgmgr(*options)

                    self.assertEqual((code, self.left_behind()), (1, before), out)
                    self.assertIn("No command can name the branch", out)
                    self.assertIn(f"git -C {self.repo} branch -m <name>", out)
                    self.assertNotIn("\u009b", out)

        git(self.repo, "branch", "-m", "renamed")
        code, out = self.pkgmgr(*FIX)

        self.assertEqual((code, self.branch()), (0, "renamed"), out)

    def test_an_interrupted_step_leaves_nothing(self) -> None:
        before = self.left_behind()
        interrupt = f"kill -INT {os.getpid()}; sleep 1"
        for step in ("signature", "commit", "other subject", "tag"):
            with self.subTest(step=step):
                hooks = []
                if step == "signature":
                    self.signs_with(interrupt)
                elif step == "commit":
                    hooks = [self.hook("post-commit", interrupt)]
                elif step == "other subject":
                    subject = "sed -i '1s/.*/a new version/' \"$1\""
                    hooks = [
                        self.hook("commit-msg", subject),
                        self.hook("post-commit", interrupt),
                    ]
                else:
                    is_set = f'[ "$1" = committed ] && grep -q {TAG}'
                    once = f'{is_set} && rm "$0" && {interrupt}'
                    hooks = [self.hook("reference-transaction", once, "exit 0")]

                code, out = self.pkgmgr(*FIX)

                self.assertEqual(code, 130, out)
                self.assert_nothing_left(before, out)
                git(self.repo, "config", "--global", "gpg.ssh.program", "ssh-keygen")
                for hook in hooks:
                    hook.unlink(missing_ok=True)
        self.assert_goes_on(out)

    def test_the_text_from_the_editor_goes_with_the_command(self) -> None:
        before = self.left_behind()
        self.while_editing("touch .git/index.lock")
        for options in ((), ("--prepare",)):
            with self.subTest(options=options):
                code, out = self.pkgmgr("release", "patch", *options, typed="y\n")

                self.assertEqual(code, 1, out)
                self.assert_nothing_left(before, out)
                wanted = " ".join(["pkgmgr release patch -m", f"'{TYPED}'", *options])
                self.assertEqual(out.splitlines()[-1].strip(), wanted)
                Path(self.repo, ".git", "index.lock").unlink()

    def test_an_empty_text_is_not_part_of_the_command(self) -> None:
        self.hook("pre-commit", "exit 1")
        with patch.dict(os.environ, {"EDITOR": "true"}):
            code, out = self.pkgmgr("release", "patch", "--no-publish", typed="y\n")

        self.assertEqual(code, 1, out)
        again = out.splitlines()[-1].strip()
        self.assertEqual(again, "pkgmgr release patch --no-publish")

    def test_a_text_like_an_option_goes_with_the_command(self) -> None:
        self.signs_with("exit 1")

        _, out = self.pkgmgr(*FIX[:2], "--message=-Fix", *FIX[4:])

        git(self.repo, "config", "--global", "--unset", "gpg.ssh.program")
        self.assert_goes_on(out)
        self.assertIn("-Fix", git(self.repo, "show", "HEAD:CHANGELOG.md"))

    def test_a_release_that_the_server_outran_leaves_nothing(self) -> None:
        other = os.path.join(self.root, "other")
        git(self.root, "clone", "-q", "-b", "feat", self.canonical, other)
        release = "git commit -q --allow-empty -m 'Release version 0.0.1'"
        tag = "git tag -a -m theirs v0.0.1"
        for theirs in (
            ("git commit -q --allow-empty -m theirs", "git push -q"),
            (release, tag, "git push -q origin feat v0.0.1"),
            ("git tag -a -m only v0.0.2", "git push -q origin v0.0.2"),
        ):
            with self.subTest(theirs=theirs):
                git(self.repo, "pull", "-q", "--ff-only")
                before = self.left_behind()
                self.while_editing(f"cd {other}", *theirs)

                code, out = self.pkgmgr("release", "patch", "--no-publish", typed="y\n")

                self.assertEqual(code, 1, out)
                self.assertEqual(self.left_behind(), before, out)
                self.assertIn("Nothing of this release is left here.", out)
        self.assertEqual(self.go_on(out)[0], 0)
        theirs = git(other, "rev-parse", TAG)
        self.assertEqual(self._tip(self.canonical, TAG), theirs)
        self.assertNotEqual(self._tip(self.canonical, "refs/tags/v0.0.3"), "")

    def test_a_branch_without_an_upstream_knows_the_tags_of_the_server(self) -> None:
        git(self.repo, "branch", "--unset-upstream")
        git(self.canonical, "tag", "-a", "-m", "theirs", "v0.0.1", self.init)

        code, out = self.pkgmgr(*FIX)

        self.assertEqual(code, 0, out)
        self.assertNotEqual(self._tip(self.canonical, "refs/tags/v0.0.2"), "")

    def test_a_second_interrupt_does_not_stop_the_way_back(self) -> None:
        before = self.left_behind()
        interrupt = f"kill -INT {os.getpid()}; sleep 1"
        signs = Path(self.root, "signs")
        self.signs_with(f"touch {signs}", interrupt)
        again = f"[ -e {signs} ] && {{ kill -INT $PPID; {interrupt}; }}"
        self.hook("reference-transaction", again, "exit 0")

        code, out = self.pkgmgr(*FIX)

        self.assertEqual(code, 130, out)
        self.assert_nothing_left(before, out)

    def test_an_interrupted_prepare_keeps_what_was_staged(self) -> None:
        project = Path(self.repo, "pyproject.toml")
        project.write_text(f"{PYPROJECT}keywords = []\n", encoding="utf-8")
        git(self.repo, "add", "pyproject.toml")
        git(self.repo, "rm", "-q", "--cached", "CHANGELOG.md")
        Path(self.repo, "CHANGELOG.md").unlink()
        before = git(self.repo, "status", "--porcelain"), git(self.repo, "write-tree")
        once = Path(self.root, "once")
        once.touch()
        interrupt = f"rm {once}; kill -INT {os.getpid()}; sleep 1"
        added = f"git ls-files | grep -q CHANGELOG.md && [ -e {once} ]"
        self.hook("post-index-change", f"{added} && {{ {interrupt}; }}", "exit 0")

        code, out = self.pkgmgr("release", "patch", "-m", "Fix", "--prepare")

        self.assertEqual(code, 130, out)
        self.assertFalse(once.exists())
        now = git(self.repo, "status", "--porcelain"), git(self.repo, "write-tree")
        self.assertEqual(now, before, out)
        self.assertEqual(self.go_on(out)[0], 0)

    def test_a_changelog_that_git_does_not_have_yet_is_put_back(self) -> None:
        changelog = Path(self.repo, "CHANGELOG.md")
        git(self.repo, "rm", "-q", "--cached", "CHANGELOG.md")
        git(self.repo, "commit", "-q", "-S", "-m", "no changelog")
        self.signs_with("exit 1")
        for text in ("# Changelog\n\nOnly here\n", None):
            with self.subTest(text=text):
                changelog.unlink()
                if text:
                    changelog.write_text(text, encoding="utf-8")
                before = self.left_behind()

                code, out = self.pkgmgr(*FIX)

                self.assertEqual(code, 1, out)
                self.assert_nothing_left(before, out)
                self.assertEqual(changelog.exists(), text is not None)
                if text:
                    self.assertEqual(changelog.read_text(encoding="utf-8"), text)

    def test_the_file_behind_a_link_is_released_and_put_back(self) -> None:
        Path(self.repo, "docs").mkdir()
        git(self.repo, "mv", "CHANGELOG.md", "docs/CHANGES.md")
        Path(self.repo, "CHANGELOG.md").symlink_to("docs/CHANGES.md")
        git(self.repo, "add", "CHANGELOG.md")
        git(self.repo, "commit", "-q", "-S", "-m", "link")
        before = self.left_behind()
        refusal = self.hook("pre-commit", "exit 1")

        code, out = self.pkgmgr(*FIX)

        self.assertEqual(code, 1, out)
        self.assert_nothing_left(before, out)

        refusal.unlink()
        self.assert_goes_on(out)
        self.assertEqual(self.released_files(), ["docs/CHANGES.md", "pyproject.toml"])


if __name__ == "__main__":
    unittest.main()
