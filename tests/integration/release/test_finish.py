from __future__ import annotations

import os
import unittest
from pathlib import Path

from tests.integration.release._case import (
    DYNAMIC,
    TAG,
    TAGGED,
    TEXT,
    PullRequestCase,
    git,
)
from tests.integration.repository.test_push_mirror_leases import ssh_url

LATEST = "refs/tags/latest^{commit}"


class FinishTests(PullRequestCase):
    def _tree(self, commit: str) -> str:
        return git(self.canonical, "rev-parse", f"{commit}^{{tree}}")

    def test_the_merged_commit_gets_the_tag_on_every_server(self) -> None:
        merge = self.merge_prepared()

        code, out = self.finish()

        self.assertEqual(code, 0, out)
        for bare in (self.canonical, self.mirror):
            self.assertEqual((self._tip(bare), self._tip(bare, TAGGED)), (merge, merge))
        self.assertEqual(self._tip(self.canonical, LATEST), merge)
        text = git(self.repo, "tag", "--list", "--format=%(contents)", "v0.0.1")
        self.assertEqual((text, self.uploads), (TEXT, ["main"]))

    def test_at_a_terminal_the_question_comes_after_the_pull(self) -> None:
        merge = self.merge_prepared()

        code, out = self.finish(typed="n\n")

        self.assertEqual((code, git(self.repo, "tag", "--list")), (1, ""), out)
        self.assert_not_released()

        code, out = self.finish(typed="y\n")

        self.assertEqual((code, self._tip(self.canonical, TAGGED)), (0, merge), out)

    def test_what_was_merged_later_is_not_part_of_the_release(self) -> None:
        self.assertEqual(self.prepare()[0], 0)
        changelog = Path(self.repo, "CHANGELOG.md")
        changelog.write_text(changelog.read_text().replace("## [0", "##  [v0"))
        git(self.repo, "add", "CHANGELOG.md")
        self.commit()
        merge = self.merge()
        git(self.repo, "switch", "-q", "feat")
        self._commit("later", None, "-S")
        later = self.merge()
        git(self.repo, "fetch", "-q", "origin")
        git(self.repo, "tag", "-a", "-m", "only here", "v9.0.0", later)
        git(self.repo, "config", "log.diffMerges", "off")

        code, out = self.finish("--expect-tree", self._tree(merge))

        self.assertEqual((code, self.uploads), (1, []), out)
        self.assertEqual(self._tip(self.canonical, TAGGED), merge)
        self.assertIn(f"git -C {self.repo} switch --detach v0.0.1", out)

        git(self.repo, "switch", "-q", "--detach", "v0.0.1")
        code, out = self.pkgmgr("publish")

        self.assertEqual((code, self.uploads), (0, ["HEAD"]), out)

    def test_the_audited_commit_of_a_rebased_pull_request_gets_the_tag(self) -> None:
        self.assertEqual(self.prepare()[0], 0)
        self.commit()
        self._commit("review", None, "-S")
        git(self.repo, "push", "-q", "origin", "feat")
        tip = self.land("feat")
        git(self.repo, "config", "log.showSignature", "true")

        code, out = self.finish("--expect-tree", self._tree(tip))

        self.assertEqual((code, self._tip(self.canonical, TAGGED)), (0, tip), out)

    def test_only_the_audited_main_of_the_server_is_released(self) -> None:
        self.merge_prepared()

        for tree in ("0" * 40, ""):
            code, out = self.finish("--expect-tree", tree)

            self.assertEqual(code, 1, out)
            self.assertIn("unaudited", out)

        self._commit("own", None, "-S")
        code, out = self.finish()

        self.assertEqual(code, 1, out)
        self.assertIn("through a pull request", out)

        git(self.repo, "switch", "-q", "feat")
        code, out = self.finish()

        self.assertEqual(code, 1, out)
        self.assertIn("main branch", out)
        self.assert_not_released()

    def test_a_main_of_another_remote_is_not_released(self) -> None:
        self.merge_prepared()
        git(self.repo, "remote", "add", "fork", ssh_url(self.mirror))
        for key in ("branch.main.pushRemote", "branch.main.remote"):
            with self.subTest(key=key):
                git(self.repo, "config", key, "fork")

                code, out = self.finish()

                self.assertEqual(code, 1, out)
                self.assertIn("belongs to fork", out)
                self.assert_not_released()
                git(self.repo, "config", key, "origin")

    def test_the_first_commit_whose_files_agree_is_released(self) -> None:
        self.assertEqual(self.prepare()[0], 0)
        changelog = Path(self.repo, "CHANGELOG.md")
        pyproject = Path(self.repo, "pyproject.toml")
        text, version = changelog.read_text(), pyproject.read_text()

        def merged(described: str, declared: str) -> str:
            git(self.repo, "switch", "-q", "feat")
            changelog.write_text(described)
            pyproject.write_text(declared)
            git(self.repo, "add", "CHANGELOG.md", "pyproject.toml")
            self.commit()
            return self.merge()

        for described, declared, reason in (
            (text.replace(TEXT, ""), version, "says nothing about version 0.0.1"),
            (text, version.replace("0.0.1", "0.0.5"), "pyproject.toml 0.0.5"),
            (text, f"<<<<<<< HEAD\n{version}", "pyproject.toml is not valid"),
        ):
            with self.subTest(reason=reason):
                merged(described, declared)

                code, out = self.finish()

                self.assertEqual(code, 1, out)
                self.assertIn(reason, out)
                self.assert_not_released()

        fixed = merged(text, version)
        code, out = self.finish()

        self.assertEqual((code, self._tip(self.canonical, TAGGED)), (0, fixed), out)

    def test_the_module_of_the_version_is_read_in_the_same_commit(self) -> None:
        module = Path(self.repo, "proj.py")
        Path(self.repo, "pyproject.toml").write_text(DYNAMIC)
        module.write_text('__version__ = "0.0.0"\n')
        git(self.repo, "add", "pyproject.toml", "proj.py")
        self.assertEqual(self.prepare()[0], 0)
        module.write_text('__version__ = "0.0.9"\n')
        git(self.repo, "add", "proj.py")
        self.commit()
        self.merge()

        git(self.repo, "switch", "-q", "feat")
        package = Path(self.repo, "proj")
        package.mkdir()
        git(self.repo, "mv", "proj.py", "proj/__init__.py")
        Path(package, "__init__.py").write_text('__version__ = "0.0.1"\n')
        git(self.repo, "add", "proj/__init__.py")
        self.commit()
        corrected = self.merge()

        code, out = self.finish()

        tagged = self._tip(self.canonical, TAGGED)
        self.assertEqual((code, tagged), (0, corrected), out)

    def test_two_versions_that_wait_are_named_and_none_is_skipped(self) -> None:
        self.assertEqual(self.prepare()[0], 0)
        changelog = Path(self.repo, "CHANGELOG.md")
        changelog.write_text(f"{changelog.read_text()}\n## [0.1.0]\n\nOther\n")
        git(self.repo, "add", "CHANGELOG.md")
        self.commit()
        self.merge()

        code, out = self.finish()

        self.assertEqual(code, 1, out)
        self.assertIn("the versions 0.0.1, 0.1.0", out)
        self.assert_not_released()

    def test_each_version_is_released_once(self) -> None:
        self.merge()

        code, out = self.finish()

        self.assertEqual(code, 1, out)
        self.assertIn("--prepare", out)
        self.assert_not_released()

        git(self.repo, "switch", "-q", "feat")
        self.merge_prepared()
        self.assertEqual(self.finish()[0], 0)
        self.uploads.clear()

        code, out = self.finish()

        self.assertEqual((code, self.uploads), (1, []), out)
        self.assertIn("v0.0.1 is released already", out)

    def test_after_a_refused_push_the_same_command_goes_on(self) -> None:
        merge = self.merge_prepared()
        for server in (self.canonical, self.mirror):
            with self.subTest(server=os.path.basename(server)):
                hook = self.refuse(TAG, server)

                tree = git(self.canonical, "rev-parse", f"{merge}^{{tree}}")
                pinned = f"--expect-tree {tree}"
                code, out = self.finish(*pinned.split())

                self.assertEqual((code, self.uploads), (1, []), out)
                self.assertIn(f"'pkgmgr release --finish {pinned}' in {self.repo}", out)
                self.assertEqual(self._tip(server, TAG), "")
                self.assertEqual(self._tip(self.canonical, LATEST), "")
                hook.unlink()

        code, out = self.finish()

        self.assertEqual((code, self.uploads), (0, ["main"]), out)
        for server, ref in ((self.mirror, TAGGED), (self.canonical, LATEST)):
            self.assertEqual(self._tip(server, ref), merge)

    def test_a_mirror_that_refuses_latest_gets_it_with_the_commands(self) -> None:
        merge = self.merge_prepared()
        hook = self.refuse("refs/tags/latest", self.mirror)

        code, out = self.finish()

        self.assertEqual((code, self.uploads), (0, ["main"]), out)
        self.assertEqual(self._tip(self.mirror, LATEST), "")

        hook.unlink()
        git(self.repo, "tag", "-d", "latest")

        self.assertEqual(self.run_printed(out), 0)
        self.assertEqual(self._tip(self.mirror, LATEST), merge)

    def test_a_tag_that_is_only_here_is_not_moved(self) -> None:
        self.merge_prepared()
        git(self.repo, "tag", "-a", "-m", "old", "v0.0.1", self.init)

        code, out = self.finish()

        self.assertEqual(code, 1, out)
        self.assertIn("tag -d v0.0.1", out)
        self.assertEqual(git(self.repo, "rev-parse", "v0.0.1^{commit}"), self.init)
        self.assert_not_released()

    def test_a_shallow_clone_does_not_guess_the_commit(self) -> None:
        self.merge_prepared()
        self.repo = os.path.join(self.root, "shallow")
        source = ssh_url(self.canonical)
        git(self.root, "clone", "-q", "--depth", "1", source, self.repo)
        os.chdir(self.repo)

        code, out = self.finish()

        self.assertEqual(code, 1, out)
        self.assertIn(f"git -C {self.repo} fetch --unshallow", out)
        self.assert_not_released()

    def test_a_preview_changes_nothing(self) -> None:
        self.merge_prepared()

        code, out = self.finish("--preview")

        self.assertEqual((code, git(self.repo, "rev-parse", "HEAD")), (1, self.init))
        self.assertIn(f"git -C {self.repo} pull --ff-only", out)

        git(self.repo, "pull", "-q", "--ff-only")
        code, out = self.finish("--preview")

        self.assertEqual((code, git(self.repo, "tag", "--list")), (0, ""), out)
        self.assert_not_released()


if __name__ == "__main__":
    unittest.main()
