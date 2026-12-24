from __future__ import annotations

import os
import unittest
from pathlib import Path

from tests.integration.release.case import (
    PYPROJECT,
    TAG,
    TAGGED,
    TYPED,
    ReleaseCase,
    git,
)

FIX = ("release", "patch", "-m", "Fix", "--force", "--no-publish")
EDIT = "echo 'keywords = []' >> pyproject.toml"
THEIRS = "git update-ref HEAD $(git commit-tree -p HEAD -m theirs HEAD^{tree})"


class ForeignWorkTests(ReleaseCase):
    def _text(self, name: str) -> str:
        return Path(self.repo, name).read_text(encoding="utf-8")

    def _spec(self, name: str) -> Path:
        path = Path(self.repo, name)
        text = "Name: proj\nVersion: 0.0.0\nRelease: 1\n\n%changelog\n"
        path.write_text(text, encoding="utf-8")
        git(self.repo, "add", "--", f"./{name}")
        git(self.repo, "commit", "-q", "-S", "-m", "spec")
        return path

    def test_what_somebody_changes_meanwhile_is_not_released(self) -> None:
        self.while_editing("echo unfinished >> init.txt", "echo a > new", "git add new")

        code, out = self.pkgmgr("release", "patch", "--no-publish", typed="y\n")

        self.assertEqual(code, 0, out)
        self.assertEqual(self.released_files(), ["CHANGELOG.md", "pyproject.toml"])
        status = git(self.repo, "status", "--porcelain").splitlines()
        self.assertEqual(
            sorted(line.split()[-1] for line in status), ["init.txt", "new"]
        )

    def test_a_release_file_that_changes_meanwhile_stops_the_release(self) -> None:
        head = git(self.repo, "rev-parse", "HEAD")
        outside = Path(self.root, "outside.toml")
        outside.write_text(PYPROJECT, encoding="utf-8")
        for named, line, text in (
            ("pyproject.toml", EDIT, f"{PYPROJECT}keywords = []\n"),
            ("pyproject.toml", f"ln -sf {outside} pyproject.toml", PYPROJECT),
            ("HEAD", "git commit -q --allow-empty -m theirs", PYPROJECT),
        ):
            with self.subTest(line=line):
                self.while_editing(line)

                code, out = self.pkgmgr("release", "patch", typed="y\n")

                self.assertEqual(code, 1, out)
                self.assertRegex(out, f"changed .*{named} while")
                self.assertIn(f"-m '{TYPED}'", out)
                self.assertEqual(self._tip(self.repo, TAG), "")
                self.assertEqual(self._text("pyproject.toml"), text)
                if named != "HEAD":
                    self.assertEqual(git(self.repo, "rev-parse", "HEAD"), head)
                    git(self.repo, "restore", "pyproject.toml")

    def test_a_file_outside_of_the_repository_is_not_changed(self) -> None:
        outside = Path(self.root, "notes.md")
        outside.write_text("# Notes\n", encoding="utf-8")
        Path(self.repo, "CHANGELOG.md").unlink()
        Path(self.repo, "CHANGELOG.md").symlink_to(outside)
        git(self.repo, "commit", "-q", "-S", "-a", "-m", "link")
        before = self.left_behind()

        code, out = self.pkgmgr(*FIX)

        self.assertEqual((code, self.left_behind()), (1, before), out)
        self.assertEqual(outside.read_text(encoding="utf-8"), "# Notes\n")
        self.assertIn("leads out of the repository", out)

    def test_a_shared_file_without_a_version_does_not_stop_a_release(self) -> None:
        shared = Path(self.root, "shared.nix")
        shared.write_text("{ outputs = _: { }; }\n", encoding="utf-8")
        Path(self.repo, "flake.nix").symlink_to(shared)
        git(self.repo, "add", "flake.nix")
        git(self.repo, "commit", "-q", "-S", "-m", "flake")

        code, out = self.pkgmgr(*FIX)

        self.assertEqual(code, 0, out)
        self.assertEqual(self.released_files(), ["CHANGELOG.md", "pyproject.toml"])
        self.assertEqual(git(self.repo, "status", "--porcelain"), "")

    def test_what_a_hook_adds_is_released_and_stays(self) -> None:
        self.hook(
            "pre-commit",
            EDIT,
            "echo gen >> init.txt",
            "git add pyproject.toml init.txt",
        )

        for version in ("v0.0.1", "v0.0.2"):
            code, out = self.pkgmgr(*FIX)

            self.assertEqual(code, 0, out)
            self.assertEqual(git(self.repo, "status", "--porcelain"), "")
            self.assertIn("init.txt", self.released_files())
            self.assertNotEqual(self._tip(self.canonical, f"refs/tags/{version}"), "")

    def test_what_a_hook_changed_is_asked_for(self) -> None:
        before = self.left_behind()
        self.signs_with("exit 1")
        for more in ("exit 1", "exit 0"):
            with self.subTest(more=more):
                changes = "echo gen >> init.txt; git add init.txt"
                refusal = self.hook("pre-commit", changes, more)

                code, out = self.pkgmgr(*FIX)

                self.assertEqual(code, 1, out)
                self.assertEqual(git(self.repo, "status", "--porcelain"), "M init.txt")
                self.assertEqual(self.run_printed(out, "y\n"), 0)
                self.assertEqual(self.left_behind(), before)
                refusal.unlink()
        git(self.repo, "config", "--global", "--unset", "gpg.ssh.program")
        self.assert_goes_on(out)

    def test_what_somebody_changed_before_a_failure_is_asked_for(self) -> None:
        before = self.left_behind()
        refusal = self.hook("pre-commit", "exit 1")
        self.while_editing(
            "echo a >> init.txt",
            "echo b >> MIRRORS",
            "echo c > new",
            "git add new MIRRORS",
        )

        code, out = self.pkgmgr("release", "patch", "--no-publish", typed="y\n")

        self.assertEqual(code, 1, out)
        status = git(self.repo, "status", "--porcelain")
        self.assertEqual(status, "M  MIRRORS\n M init.txt\nA  new")
        self.assertEqual(self.run_printed(out, "n\n"), 0)
        self.assertEqual(git(self.repo, "status", "--porcelain"), status)

        self.assertEqual(self.run_printed(out, "y\n"), 0)
        self.assertEqual(self.left_behind(), before)
        refusal.unlink()
        self.assert_goes_on(out)

    def test_a_new_file_that_a_hook_takes_is_not_offered_for_removal(self) -> None:
        Path(self.repo, "notes.txt").write_text("mine", encoding="utf-8")
        self.hook("pre-commit", "git add -A")
        self.signs_with("exit 1")

        code, out = self.pkgmgr(*FIX)

        self.assertEqual(code, 1, out)
        self.assertEqual(git(self.repo, "status", "--porcelain"), "?? notes.txt")
        self.assertIn("notes.txt: a hook had put that", out)
        self.assertNotIn("rm -i", out)

    def test_a_branch_that_somebody_switched_to_gets_no_tag(self) -> None:
        git(self.repo, "branch", "elsewhere")
        before = self.left_behind()
        for more in ("exit 1", 'exec ssh-keygen "$@"'):
            with self.subTest(more=more):
                self.signs_with("git switch -q elsewhere", f"cd - > /dev/null; {more}")

                code, out = self.pkgmgr(*FIX)

                self.assertEqual((code, self.branch()), (1, "elsewhere"), out)
                self.assertEqual(self._tip(self.repo, TAG), "")
                self.assertEqual(git(self.repo, "status", "--porcelain"), "")
                self.assertEqual(self.run_printed(out), 0)
                self.assertEqual((self.branch(), self.left_behind()), ("feat", before))
        git(self.repo, "config", "--global", "--unset", "gpg.ssh.program")
        self.assert_goes_on(out)

    def _once_set(self, tag: str, *lines: str) -> None:
        """
        Args:
            tag: a tag that the release sets.
            lines: what somebody else does in the checkout right after that.
        """
        program = self.program("once", *lines)
        is_set = f'[ "$1" = committed ] && grep -q "{tag}$"'
        self.hook(
            "reference-transaction", f'{is_set} && rm "$0" && {program}', "exit 0"
        )

    def test_a_switch_before_the_push_sends_nothing(self) -> None:
        git(self.repo, "switch", "-q", "-c", "elsewhere")
        private = self._commit("private", None, "-S")
        git(self.repo, "switch", "-q", "feat")
        before = self.left_behind()
        self._once_set(TAG, "git switch -q elsewhere")

        code, out = self.pkgmgr(*FIX)

        self.assertEqual((code, self.branch()), (1, "elsewhere"), out)
        self.assertEqual(git(self.repo, "rev-parse", "HEAD"), private)
        for ref in ("refs/heads/elsewhere", TAG):
            self.assertEqual(self._tip(self.canonical, ref), "")
        self.assertEqual(self.run_printed(out), 0)
        self.assertEqual((self.branch(), self.left_behind()), ("feat", before))
        self.assert_goes_on(out)

    def test_a_commit_before_the_upload_is_no_part_of_it(self) -> None:
        mine = "git commit -q --allow-empty -m mine"
        self._once_set("refs/tags/latest", mine)

        code, out = self.pkgmgr(*FIX[:-1], "--close")

        self.assertEqual((code, self.uploads), (1, []), out)
        self.assertIn("'pkgmgr publish'", out)
        self.assertIn(f"git -C {self.repo} switch --detach v0.0.1", out)
        self.assertEqual(self._tip(self.canonical), self.init)

        git(self.repo, "switch", "-q", "--detach", "v0.0.1")
        self.assertEqual(self.pkgmgr("publish")[0], 0)
        self.assertEqual(self.uploads, ["HEAD"])

    def test_work_on_a_detached_head_gets_a_branch(self) -> None:
        mine = "git add mine && git commit -q -m mine"
        self.signs_with("git switch -q --detach", f"echo a > mine && {mine}", "exit 1")

        code, out = self.pkgmgr(*FIX)

        work = git(self.repo, "rev-parse", "HEAD")
        self.assertEqual(code, 1, out)
        self.assertEqual(self.run_printed(out), 0)
        self.assertEqual(self.branch(), "feat")
        self.assertIn("kept-", git(self.repo, "branch", "--contains", work))
        git(self.repo, "config", "--global", "--unset", "gpg.ssh.program")
        self.assert_goes_on(out)

    def test_a_commit_in_the_place_of_the_release_one_stays(self) -> None:
        drop = "git reset -q --hard HEAD^"
        mine = "echo a > mine && git add mine && git commit -q -m mine"
        self.signs_with(drop, mine, "exit 1")

        code, out = self.pkgmgr(*FIX)

        self.assertEqual(code, 1, out)
        self.assertEqual(git(self.repo, "log", "-1", "--format=%s"), "mine")
        self.assertEqual(git(self.repo, "status", "--porcelain"), "")
        self.assertNotIn("revert", out)
        git(self.repo, "config", "--global", "--unset", "gpg.ssh.program")
        self.assert_goes_on(out)

    def test_a_message_that_somebody_amended_stays(self) -> None:
        amend = "git commit -q --amend -m 'Release version 0.0.1' -m precious"
        self.signs_with(amend, "exit 1")

        code, out = self.pkgmgr(*FIX)

        self.assertEqual(code, 1, out)
        self.assertIn("precious", git(self.repo, "log", "-1", "--format=%B"))
        self.assertIn("stays, because somebody changed it", out)

    def test_a_change_after_the_version_was_written_is_kept(self) -> None:
        git(self.repo, "rm", "-q", "CHANGELOG.md")
        git(self.repo, "commit", "-q", "-S", "-m", "no changelog")
        _, *before = self.left_behind()
        self.while_editing("true")
        for named, line in (
            ("pyproject.toml", EDIT),
            ("pyproject.toml", f"{EDIT}; {THEIRS}"),
            ("CHANGELOG.md", "echo mine >> CHANGELOG.md"),
        ):
            with self.subTest(line=line):
                refusal = self.hook("pre-commit", line, "exit 1")

                code, out = self.pkgmgr("release", "patch", "--no-publish", typed="y\n")

                self.assertEqual(code, 1, out)
                self.assertRegex(self._text(named), "keywords|mine")
                self.assertIn(f"-m '{TYPED}'", out)
                self.assertEqual(self.run_printed(out, "y\n"), 0)
                self.assertEqual([*self.left_behind()[1:]], before, out)
                refusal.unlink()
        self.assert_goes_on(out)

    def test_an_index_that_is_locked_costs_no_edit(self) -> None:
        self.hook(
            "pre-commit",
            EDIT,
            "(while [ -e .git/index.lock ]; do :; done; touch .git/index.lock) &",
            "exit 1",
        )
        before = self.left_behind()
        with self.slow_undo():
            code, out = self.pkgmgr(*FIX)

        self.assertEqual(code, 1, out)
        Path(self.repo, ".git", "index.lock").unlink()
        self.assertEqual(self.run_printed(out, "n\n"), 0)
        self.assertIn("keywords", self._text("pyproject.toml"))
        self.assertEqual(git(self.repo, "diff", "--cached", "--name-only"), "")

        self.assertEqual(self.run_printed(out, "y\n"), 0)
        self.assertEqual(self.left_behind(), before)

    def test_a_release_commit_that_somebody_built_on_stays(self) -> None:
        head = git(self.repo, "rev-parse", "HEAD")
        for built in (
            "git branch theirs",
            "git branch feat\u00a0",
            "git commit -q --allow-empty -m theirs",
        ):
            with self.subTest(built=built):
                self.signs_with(built, "exit 1")

                code, out = self.pkgmgr(*FIX)

                self.assertEqual(code, 1, out)
                self.assertNotEqual(git(self.repo, "rev-parse", "HEAD"), head)
                self.assertEqual(git(self.repo, "status", "--porcelain"), "")
                self.assertIn("revert --no-edit", out)

                self.assertEqual(self.run_printed(out), 0)
                self.assertEqual(git(self.repo, "diff", "--stat", head), "")
                git(self.repo, "reset", "-q", "--hard", head)

    def test_a_commit_that_somebody_made_before_the_release_one_stays(self) -> None:
        start, *before = self.left_behind()
        refusal = self.hook("pre-commit", THEIRS, "exit 1")

        code, out = self.pkgmgr(*FIX)

        self.assertEqual(code, 1, out)
        head = git(self.repo, "rev-parse", "HEAD")
        self.assertEqual(git(self.repo, "rev-parse", "HEAD^"), start)
        self.assert_nothing_left((head, *before), out)

        refusal.unlink()
        self.assert_goes_on(out)

    def test_a_tag_that_a_server_has_is_never_deleted(self) -> None:
        self.refuse("refs/heads/feat", self.mirror)

        code, out = self.pkgmgr(*FIX)

        self.assertEqual(code, 1, out)
        released = self._tip(self.repo, TAGGED)
        self.assertEqual(self._tip(self.canonical, TAGGED), released)
        self.assertEqual(git(self.repo, "rev-parse", "HEAD"), released)
        self.assertIn(f"'pkgmgr release --retry --no-publish' in {self.repo}", out)

    def test_odd_names_of_files_are_taken_as_they_are(self) -> None:
        other = Path(self.repo, "z.spec")
        for name in ("-x.spec", "*.spec", "p\u00e4ck.spec", "a\x1b[2Kb.spec"):
            with self.subTest(name=name):
                spec = self._spec(name)
                before = self.left_behind()
                refusal = self.hook("pre-commit", f"echo '# x' >> './{name}'", "exit 1")

                code, out = self.pkgmgr(*FIX)

                self.assertEqual(code, 1, out)
                self.assertNotIn("\x1b", out.rpartition("[ERROR]")[2])
                self.assertEqual(self.run_printed(out, "y\n"), 0, out)
                self.assertEqual(self.left_behind(), before)

                refusal.unlink()
                other.write_text("theirs", encoding="utf-8")
                code, out = self.go_on(out)

                self.assertEqual(code, 0, out)
                self.assertEqual(git(self.repo, "status", "--porcelain"), "?? z.spec")
                other.unlink()
                git(self.repo, "rm", "-q", "--", f":(literal){name}")
                git(self.repo, "commit", "-q", "-S", "-m", "no spec")
                self.assertFalse(os.path.lexists(spec))


if __name__ == "__main__":
    unittest.main()
