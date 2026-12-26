from __future__ import annotations

import os
import unittest
from pathlib import Path
from unittest.mock import patch

from pkgmgr.actions.publish import PublishError
from tests.integration.release._case import TAG, PullRequestCase, git
from tests.integration.repository.test_push_mirror_leases import ssh_url

LATEST = "refs/tags/latest^{commit}"
RELEASE = ("release", "patch", "-m", "Fix", "--force", "--no-publish")


class RetryTests(PullRequestCase):
    def _refused_by(self, server: str) -> None:
        hook = self.refuse(f"refs/heads/{self.branch()}", server)
        code, out = self.pkgmgr(*RELEASE)
        self.assertEqual(code, 1, out)
        hook.unlink()

    def _outrun(self) -> None:
        other = os.path.join(self.root, "other")
        git(self.root, "clone", "-q", "-b", self.branch(), self.canonical, other)
        git(other, "commit", "-q", "--allow-empty", "-m", "theirs")
        git(other, "push", "-q")

    def _way_on(self, *argv: str) -> str:
        """
        Args:
            argv: a release of which the server takes all but `latest`.

        Returns:
            What it prints after git has said why.
        """
        code, out = self.pkgmgr(*argv)

        self.assertEqual((code, self._tip(self.canonical, LATEST)), (0, ""), out)
        self.assertNotEqual(self._tip(self.canonical, TAG), "")
        _, found, way = out.partition("The release itself is done.")
        self.assertTrue(found, out)
        return way[: way.index("refs/tags/latest")]

    def test_every_release_says_the_same_when_only_latest_is_refused(self) -> None:
        hook = self.refuse("refs/tags/latest", self.canonical)
        one_step = self._way_on(*RELEASE)
        retried = self._way_on("release", "--retry", "--no-publish")
        self.land("feat")
        finished = self._way_on("release", "--finish", "--no-publish")

        self.assertEqual((retried, finished), (one_step, one_step))

        hook.unlink()
        self.assertEqual(self.run_printed(f"{retried}refs/tags/latest"), 0)
        tagged = self._tip(self.canonical, f"{TAG}^{{commit}}")
        self.assertEqual(self._tip(self.canonical, LATEST), tagged)

    def test_latest_is_left_to_a_newer_version_of_the_server(self) -> None:
        newer = f"git --git-dir={self.canonical} tag -a -m newer"
        tags = (f"{newer} {tag} {self.init}" for tag in ("v0.0.2", "latest"))
        self.hook("post-commit", 'rm "$0"', *tags)
        for release in (RELEASE, ("release", "--retry", "--no-publish")):
            with self.subTest(release=release):
                code, out = self.pkgmgr(*release)

                latest = self._tip(self.canonical, LATEST)
                self.assertEqual((code, latest), (0, self.init), out)

    def test_a_retry_that_the_server_outran_names_the_way_back(self) -> None:
        before = self.left_behind()
        self._refused_by(self.canonical)
        self._outrun()

        code, out = self.pkgmgr("release", "--retry", "--no-publish")

        self.assertEqual((code, self._tip(self.canonical, TAG)), (1, ""), out)
        self.assertNotIn("sends them again", out)

        Path(self.repo, "pyproject.toml").write_text("mine", encoding="utf-8")
        self.assertNotEqual(self.run_printed(out), 0)
        self.assertNotEqual(self._tip(self.repo, TAG), "")

        git(self.repo, "restore", "pyproject.toml")
        init = Path(self.repo, "init.txt")
        for text in ("staged", "on the disk"):
            init.write_text(text, encoding="utf-8")
            if text == "staged":
                git(self.repo, "add", "init.txt")
        self.assertNotEqual(self.run_printed(out), 0)
        self.assertEqual(git(self.repo, "show", ":init.txt"), "staged")

        git(self.repo, "reset", "-q", "--hard")
        self._commit("precious", None, "-S")
        mine = self.left_behind()
        self.assertNotEqual(self.run_printed(out), 0)
        self.assertEqual(self.left_behind(), mine)

        git(self.repo, "reset", "-q", "--hard", "HEAD^")
        git(self.repo, "switch", "-q", "-c", "theirs")
        theirs = git(self.repo, "rev-parse", "HEAD")
        self.assertEqual(self.run_printed(out), 0)
        self.assertEqual((self.branch(), self.left_behind()), ("feat", before))
        self.assertEqual(git(self.repo, "rev-parse", "theirs"), theirs)
        self.assertNotEqual(self.run_printed(out), 0)
        self.assertEqual(self.left_behind(), before)
        self.assertEqual(self.pkgmgr(*RELEASE)[0], 0)

    def _taken(self) -> tuple[str, str, str]:
        """
        Returns:
            What was there before a release whose tag the server has as another one.
        """
        before = self.left_behind()
        self._refused_by(self.canonical)
        git(self.canonical, "tag", "-a", "-m", "theirs", "v0.0.1", self.init)
        return before

    def test_a_retry_without_a_branch_names_the_way_back(self) -> None:
        before = self._taken()
        git(self.repo, "switch", "-q", "--detach")

        _, out = self.pkgmgr("release", "--retry", "--no-publish")

        self.assertIn("cannot be sent any more", out)
        git(self.repo, "switch", "-q", "-c", "theirs")
        theirs = self.left_behind()
        self.assertNotEqual(self.run_printed(out), 0)
        self.assertEqual(self.left_behind(), theirs)

        git(self.repo, "switch", "-q", "--detach")
        self.assertEqual(self.run_printed(out), 0)
        self.assertEqual(self.left_behind(), before)

    def test_the_way_back_leaves_no_work_without_a_branch(self) -> None:
        self._taken()
        _, out = self.pkgmgr("release", "--retry", "--no-publish")
        git(self.repo, "switch", "-q", "--detach")
        self._commit("precious", None, "-S")
        mine = self.left_behind()

        self.assertNotEqual(self.run_printed(out), 0)

        self.assertEqual((self.branch(), self.left_behind()), ("HEAD", mine))

    def test_a_retry_with_a_tag_that_is_taken_names_the_way_back(self) -> None:
        before = self._taken()

        code, out = self.pkgmgr("release", "--retry", "--no-publish")

        self.assertEqual(code, 1, out)
        self.assertNotIn("sends them again", out)
        self.assertEqual(self.run_printed(out), 0)
        self.assertEqual(self.left_behind(), before)
        self.assertEqual(self.pkgmgr(*RELEASE)[0], 0)
        self.assertNotEqual(self._tip(self.canonical, "refs/tags/v0.0.2"), "")

    def test_a_branch_whose_name_only_ends_the_same_is_another_one(self) -> None:
        branch = self.branch()
        tree = f"{branch}^{{tree}}"
        theirs = git(self.canonical, "commit-tree", tree, "-m", "theirs")
        longer = f"refs/heads/x/refs/heads/{branch}"
        git(self.canonical, "update-ref", longer, theirs)

        self._refused_by(self.canonical)

        self.assertNotEqual(self._tip(self.repo, TAG), "")
        code, out = self.pkgmgr("release", "--retry", "--no-publish")
        self.assertEqual(code, 0, out)
        self.assertNotEqual(self._tip(self.canonical, TAG), "")

    def test_a_silent_server_is_not_said_to_have_the_tag(self) -> None:
        self._refused_by(self.canonical)
        self._outrun()
        away = f"{self.mirror}.away"
        os.rename(self.mirror, away)

        code, out = self.pkgmgr("release", "--retry", "--no-publish")

        self.assertEqual(code, 1, out)
        self.assertRegex(out, r"mirror\.git does not say whether it has v0\.0\.1")
        self.assertNotIn("  git ", out)

        os.rename(away, self.mirror)
        _, out = self.pkgmgr("release", "--retry", "--no-publish")

        self.assertIn("cannot be sent any more", out)

    def test_a_version_below_a_newer_commit_is_sent_with_the_command(self) -> None:
        _, out = self.pkgmgr("release", "--retry", "--no-publish")

        self.assertIn("No version tag on HEAD", out)
        self.assertNotIn("  git ", out)

        self._refused_by(self.canonical)
        self._commit("later", None, "-S")
        git(self.repo, "tag", "v9.9.9\u2003")

        code, out = self.pkgmgr("release", "--retry")

        self.assertEqual(code, 1, out)
        self.assertIn("switch --detach v0.0.1", out)
        self.assertEqual(self.run_printed(out), 0)
        for server in (self.canonical, self.mirror):
            self.assertEqual(self._tip(server, TAG), self._tip(self.repo, TAG))
            tip = self._tip(server, "refs/heads/feat")
            self.assertEqual(tip, git(self.repo, "rev-parse", "HEAD"))

        code, out = self.pkgmgr("release", "--retry")

        self.assertEqual((code, self.uploads), (1, []), out)
        self.assertNotIn("  git ", out)

    def test_an_outrun_tag_on_real_work_names_no_reset(self) -> None:
        self._commit("work", None, "-S")
        git(self.repo, "tag", "-a", "-m", "by hand", "v0.0.1")
        self._outrun()

        code, out = self.pkgmgr("release", "--retry", "--no-publish")

        self.assertEqual(code, 1, out)
        self.assertIn("cannot be sent any more", out)
        self.assertNotIn("reset --keep", out)

    def test_a_retry_publishes_although_the_branch_has_moved_on(self) -> None:
        refused = PublishError("no network")
        with patch("pkgmgr.actions.publish.workflow._upload", side_effect=refused):
            code, out = self.pkgmgr(*RELEASE[:-1], "--close")
        self.assertEqual((code, self.uploads), (1, []), out)
        self._outrun()

        _, out = self.pkgmgr("release", "--retry", "--close", "--force")

        self.assertEqual(self.uploads, ["feat"], out)
        self.assertIn("feat has newer commits on origin", out)
        self.assertNotIn("sends them again", out)

    def test_a_mirror_that_the_branch_passed_by_gets_the_tag(self) -> None:
        with_user = f"ssh://alice@localhost{self.mirror}"
        push_urls = ("remote", "set-url", "--push", "origin")
        git(self.repo, *push_urls, with_user, f"{self.mirror}$")
        self._refused_by(self.mirror)
        self._outrun()

        code, out = self.pkgmgr("release", "--retry", "--no-publish")

        self.assertEqual((code, self._tip(self.mirror, TAG)), (1, ""), out)

        self.assertEqual(self.run_printed(out), 0)
        tag = self._tip(self.repo, TAG)
        self.assertEqual(self._tip(self.mirror, TAG), tag)
        self.assertEqual(self.pkgmgr("release", "--retry", "--no-publish")[0], 0)

    def test_a_mirror_with_another_tag_gets_no_command(self) -> None:
        self._refused_by(self.mirror)
        self._outrun()
        git(self.mirror, "tag", "-a", "-m", "theirs", "v0.0.1", self.init)

        code, out = self.pkgmgr("release", "--retry", "--no-publish")

        self.assertEqual(code, 1, out)
        self.assertIn("mirror.git has another v0.0.1", out)
        self.assertNotIn("  git ", out)

    def test_a_server_that_gets_no_push_may_miss_the_tag(self) -> None:
        git(self.repo, "config", "remote.origin.url", ssh_url(self.mirror))
        key = "remote.origin.pushurl"
        git(self.repo, "config", "--replace-all", key, ssh_url(self.canonical))
        self.assertEqual(self.pkgmgr(*RELEASE)[0], 0)
        self._outrun()
        git(self.canonical, "push", "-q", self.mirror, "feat")

        code, out = self.pkgmgr("release", "--retry", "--no-publish")

        self.assertEqual((code, self._tip(self.mirror, TAG)), (0, ""), out)

    def test_a_tag_that_came_without_its_commit_names_the_merge(self) -> None:
        git(self.repo, "switch", "-q", "-c", "+feat")
        git(self.repo, "push", "-q", "-u", "origin", "refs/heads/+feat")
        self._refused_by(self.canonical)
        git(self.repo, "push", "-q", "origin", "v0.0.1")
        self._outrun()
        feat = self._tip(self.canonical, "refs/heads/feat")

        code, out = self.pkgmgr("release", "--retry")

        self.assertEqual(code, 1, out)
        self.assertNotIn("sends them again", out)
        git(self.repo, "switch", "-q", "feat")
        self.assertEqual(self.run_printed(out), 0)
        merged = git(self.canonical, "branch", "--contains", "v0.0.1")
        self.assertEqual(merged.split(), ["+feat"])
        self.assertEqual(self._tip(self.canonical, "refs/heads/feat"), feat)

        self.assertIn("switch --detach v0.0.1", out)
        git(self.repo, "switch", "-q", "--detach", "v0.0.1")
        self.assertEqual(self.pkgmgr("publish")[0], 0)
        self.assertEqual(self.uploads, ["HEAD"])

    def test_a_release_that_a_fork_outran_leaves_nothing(self) -> None:
        fork = self.fork()
        theirs = f"$(git -C {fork} commit-tree -p feat -m theirs feat^{{tree}})"
        self.while_editing(f"git -C {fork} update-ref refs/heads/feat {theirs}")
        before = self.left_behind()

        code, out = self.pkgmgr("release", "patch", "--no-publish", typed="y\n")

        self.assertEqual((code, self.left_behind()), (1, before), out)
        self.assertIn("Nothing of this release is left here.", out)
        self.assertEqual(self._tip(fork, TAG), "")

    def test_a_retry_pushes_to_a_fork_whatever_origin_has(self) -> None:
        fork = self.fork()
        self._refused_by(fork)
        git(self.repo, "push", "-q", "origin", "feat", "v0.0.1")
        self._outrun()

        code, out = self.pkgmgr("release", "--retry", "--no-publish")

        self.assertEqual(
            (code, self._tip(fork, TAG)), (0, self._tip(self.repo, TAG)), out
        )

    def test_a_refused_config_runs_no_program(self) -> None:
        self._refused_by(self.canonical)
        ran = Path(self.root, "ran")
        program = self.program("evil", f"touch {ran}", "exit 1")
        git(self.repo, "config", "--global", "protocol.ext.allow", "always")
        for key, value in (
            ("core.sshCommand", str(program)),
            ("remote.origin.pushurl", f"ext::{program}"),
            ("remote.origin.url", f"ext::{program}"),
        ):
            with self.subTest(key=key):
                git(self.repo, "config", "--local", "--replace-all", key, value)

                code, out = self.pkgmgr("release", "--retry", "--no-publish")

                self.assertEqual((code, ran.exists()), (1, False), out)
                self.assertIn("sends them again" if "url" in key else key.lower(), out)
                git(self.repo, "config", "--local", "--unset-all", key)

    def test_no_command_names_a_remote_that_is_an_option(self) -> None:
        self._refused_by(self.canonical)
        git(self.repo, "push", "-q", "origin", "v0.0.1")
        self._outrun()
        name = "--upload-pack=evil"
        git(self.repo, "config", f"remote.{name}.url", ssh_url(self.canonical))
        git(self.repo, "config", "remote.pushDefault", name)

        code, out = self.pkgmgr("release", "--retry", "--no-publish")

        self.assertEqual(code, 1, out)
        self.assertNotIn("  git ", out)

    def test_a_config_that_changes_meanwhile_runs_no_program(self) -> None:
        ran = Path(self.root, "ran")
        program = self.program("evil", f"touch {ran}", "exit 1")
        self.hook("post-commit", f"git config --local core.sshCommand {program}")

        code, out = self.pkgmgr(*RELEASE)

        self.assertEqual((code, ran.exists()), (1, False), out)


if __name__ == "__main__":
    unittest.main()
