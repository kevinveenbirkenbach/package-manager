from __future__ import annotations

import os
import re
import unittest
from pathlib import Path
from unittest.mock import patch

from tests.integration.release._case import (
    TAG,
    TAGGED,
    PullRequestCase,
    ReleaseCase,
    git,
)
from tests.integration.repository.test_push_mirror_leases import ssh_url
from tests.unit.pkgmgr.actions.repository.test_closed_on_github import (
    ONE,
    RulesOfGithub,
    closing,
    on_github,
)

OTHER_URL = "ssh://t@localhost"
SSH_TO_GITHUB = Path(__file__).with_name("sources") / "ssh_to_github.sh"
CLOSED = """branches:
  - default: true
    protection:
      required_status_checks: null
      enforce_admins: true
      required_pull_request_reviews:
        required_approving_review_count: 0
      restrictions: null
"""


class DeclaredClosedMainTests(ReleaseCase):
    def setUp(self) -> None:
        super().setUp()
        declaration = Path(self.repo, ".github", "repository.yml")
        declaration.parent.mkdir()
        declaration.write_text(CLOSED)
        git(self.repo, "add", ".github")
        git(self.repo, "commit", "-q", "-S", "-m", "rules")
        git(self.repo, "push", "-q", "origin", "feat")

    def _assert_no_release(self) -> None:
        code, out = self.pkgmgr("release", "patch", "-m", "Fix", "--force")

        self.assertEqual((code, git(self.repo, "tag", "--list")), (1, ""), out)
        self.assertIn("only through a pull request", out)

    def test_commands_that_push_main_stop_before_the_first_change(self) -> None:
        head = git(self.repo, "rev-parse", "HEAD")
        release = ("release", "patch", "-m", "Fix", "--force")
        for branch, way, *argv in (
            ("feat", "--prepare", *release, "--close"),
            ("feat", "branch cleanup", "branch", "close", "feat", "--force"),
            ("main", "--prepare", *release),
            ("feat", "Leave --close out", "release", "--retry", "--close"),
        ):
            with self.subTest(branch=branch, command=argv[0]):
                git(self.repo, "switch", "-q", "-C", branch, "feat")

                code, out = self.pkgmgr(*argv)

                self.assertEqual(code, 1, out)
                self.assertIn("only through a pull request", out)
                self.assertIn(way, out)
                self.assertEqual(git(self.repo, "rev-parse", "HEAD"), head)
                self.assertEqual(self._tip(self.canonical), self.init)
                self.assertEqual(self._tip(self.canonical, TAG), "")

    def test_a_rule_that_comes_with_the_pull_closes_main_too(self) -> None:
        git(self.canonical, "update-ref", "refs/heads/main", "refs/heads/feat")
        git(self.repo, "switch", "-q", "main")

        self._assert_no_release()

        pulled = self._tip(self.canonical)
        self.assertEqual(git(self.repo, "rev-parse", "HEAD"), pulled)

    def test_a_local_branch_named_origin_main_does_not_open_main(self) -> None:
        git(self.repo, "switch", "-q", "-C", "main", "feat")
        git(self.repo, "fetch", "-q", "origin")
        git(self.repo, "remote", "set-head", "origin", "main")
        git(self.repo, "branch", "origin/main")

        self._assert_no_release()

    def test_an_unclear_default_branch_does_not_open_main(self) -> None:
        git(self.repo, "switch", "-q", "-C", "main", "feat")
        git(self.repo, "fetch", "-q", "origin")
        head = "refs/remotes/origin/HEAD"
        tag = f"update-ref refs/tags/{head} HEAD"
        for reason, *commands in (
            ("branch is gone", f"symbolic-ref {head} refs/remotes/origin/master"),
            ("names a commit", f"update-ref --no-deref {head} HEAD"),
            ("tag has its name", "remote set-head origin main", tag),
        ):
            with self.subTest(reason=reason):
                for command in commands:
                    git(self.repo, *command.split())

                code, out = self.pkgmgr("release", "patch", "-m", "Fix", "--force")

                self.assertEqual((code, self._tip(self.repo, TAG)), (1, ""), out)
                self.assertIn("only through a pull request", out)

    def test_a_branch_beside_the_default_one_takes_a_merge(self) -> None:
        git(self.repo, "push", "-q", "origin", "main:refs/heads/develop")
        git(self.repo, "branch", "develop", "main")
        git(self.repo, "fetch", "-q", "origin")
        git(self.repo, "remote", "set-head", "origin", "main")

        code, out = self.pkgmgr(
            "branch", "close", "feat", "--base", "develop", "--force"
        )

        self.assertEqual((code, self._tip(self.canonical)), (0, self.init), out)
        self.assertEqual(self._tip(self.canonical, "refs/heads/feat"), "")

    def test_a_branch_is_still_released_in_one_step(self) -> None:
        code, out = self.pkgmgr("release", "patch", "-m", "Fix", "--force")

        self.assertEqual(code, 0, out)
        tip = self._tip(self.canonical, "refs/heads/feat")
        self.assertEqual(self._tip(self.canonical, TAGGED), tip)


class RefusingMirrorTests(ReleaseCase):
    def test_a_mirror_that_refuses_main_needs_only_a_retry(self) -> None:
        self.refuse("refs/heads/main", self.mirror)
        git(self.repo, "config", "remote.origin.url", OTHER_URL + self.canonical)

        out = self.fail_on_main()

        self.assertEqual(self._tip(self.canonical, TAGGED), self._tip(self.canonical))
        self.assertIn("release --retry", out)
        self.assertNotIn("pull request", out)

    def test_a_main_that_goes_to_another_remote_needs_only_a_retry(self) -> None:
        self.refuse("refs/heads/main", self.mirror)
        git(self.repo, "remote", "add", "fork", ssh_url(self.mirror))
        git(self.repo, "config", "branch.main.pushRemote", "fork")

        out = self.fail_on_main()

        self.assertIn("release --retry", out)
        self.assertNotIn("reset --keep", out)


class RefusedMainTests(PullRequestCase):
    def test_a_refused_main_goes_to_no_mirror(self) -> None:
        key = "remote.origin.pushurl"
        for url in (ssh_url(self.canonical), OTHER_URL + self.canonical):
            with self.subTest(url=url.partition("@")[0]):
                git(self.repo, "config", "remote.origin.url", url)
                git(self.repo, "config", "--unset-all", key)
                for server in (self.mirror, self.canonical):
                    git(self.repo, "config", "--add", key, ssh_url(server))
                before = git(self.repo, "rev-parse", "HEAD")

                out = self.fail_on_main()

                self.assertIn("reset --keep", out)
                self.assertEqual(self._tip(self.mirror), self.init)
                self.assertEqual(self._tip(self.mirror, TAG), "")
                git(self.repo, "tag", "-d", "v0.0.1")
                git(self.repo, "reset", "-q", "--hard", before)
                git(self.repo, "switch", "-q", "feat")

    def test_the_release_commit_gets_there_with_the_printed_commands(self) -> None:
        out = self.fail_on_main()

        self.assert_not_released()

        printed = out
        released = ("rev-parse", "HEAD", "v0.0.1^{commit}")
        before = git(self.repo, *released)
        git(self.canonical, "update-ref", "refs/heads/chore", self.init)

        self.assertNotEqual(self.run_printed(printed), 0)
        self.assertEqual(git(self.repo, *released), before)

        git(self.canonical, "update-ref", "-d", "refs/heads/chore")
        git(self.repo, "switch", "-q", "-c", "unfinished", "feat")
        self._commit("work", None, "-S")
        work = git(self.repo, "rev-parse", "HEAD")
        self.assertEqual(self.run_printed(printed), 0)
        self.assertEqual(self.branch(), "main")
        self.assertEqual(git(self.repo, "rev-parse", "unfinished"), work)
        squashed = self.land("chore/release-v0.0.1", "main")
        code, out = self.finish()

        self.assertEqual((code, self._tip(self.canonical, TAGGED)), (0, squashed), out)

    def test_a_tag_named_like_the_servers_main_does_not_move_main(self) -> None:
        git(self.canonical, "update-ref", "refs/tags/origin/main", "refs/heads/feat")
        self.assertNotEqual(self._tip(self.canonical, "refs/heads/feat"), self.init)

        self.assertEqual(self.run_printed(self.fail_on_main()), 0)

        self.assertEqual(git(self.repo, "rev-parse", "refs/heads/main"), self.init)

    def test_the_printed_finish_publishes_only_what_was_asked_for(self) -> None:
        out = self.fail_on_main("--no-publish", "--close")
        self.assertEqual(self.run_printed(out), 0)
        self.land("chore/release-v0.0.1", "main")
        printed = re.findall(r"run 'pkgmgr ([^']*)'", out)[0]

        code, out = self.pkgmgr(*printed.split())

        self.assertEqual((code, self.uploads), (0, []), out)
        self.assertNotEqual(self._tip(self.canonical, TAG), "")


class ClosedOnGithubTests(ReleaseCase):
    def setUp(self) -> None:
        super().setUp()
        Path(self.root, "me").symlink_to(self.root)
        servers = patch.dict(os.environ, {"SERVERS": self.root})
        servers.start()
        self.addCleanup(servers.stop)
        git(self.repo, "config", "--global", "core.sshCommand", str(SSH_TO_GITHUB))
        git(self.repo, "config", "--unset-all", "remote.origin.pushurl")
        url = "git@github.com:me/canonical.git"
        git(self.repo, "config", "remote.origin.url", url)
        self.release = ("release", "patch", "-m", "Fix", "--force")

    def test_a_refused_release_changes_nothing(self) -> None:
        git(self.canonical, "update-ref", "refs/heads/main", "refs/heads/feat")
        ahead = self._tip(self.canonical)
        for branch, *options in (("main",), ("feat",), ("feat", "--close")):
            with self.subTest(branch=branch, options=options):
                git(self.repo, "switch", "-q", branch)
                before = (self.left_behind(), git(self.repo, "for-each-ref"))
                github = RulesOfGithub(closing(ONE), {ONE: "never"})

                with on_github(github, "token"):
                    code, out = self.pkgmgr(*self.release, *options)

                self.assertEqual(code, 1, out)
                self.assertIn("release patch --prepare", out)
                self.assertIn("release --finish", out)
                self.assertNotIn("token", out)
                after = (self.left_behind(), git(self.repo, "for-each-ref"))
                self.assertEqual(after, before, out)
                self.assertEqual(self._tip(self.canonical), ahead)
                self.assertEqual(self._tip(self.canonical, TAG), "")

    def test_the_way_on_publishes_nothing_either(self) -> None:
        with on_github(RulesOfGithub(closing(ONE), {ONE: "never"}), "token"):
            _, out = self.pkgmgr(*self.release, "--close", "--no-publish")

        for command in ("release patch --prepare", "release --finish"):
            self.assertIn(f"'pkgmgr {command} --no-publish'", out)

    def test_closing_asks_about_main_too(self) -> None:
        github = RulesOfGithub([], {})
        for options, asked in ((("--close",), ["feat", "main"]), ((), ["feat"])):
            with self.subTest(options=options), on_github(github, "token"):
                github.asked.clear()
                self.pkgmgr(*self.release, *options)

                rules = "me/canonical/rules/branches"
                there = [f"{rules}/{name}?per_page=100" for name in asked]
                self.assertEqual(github.asked, there)
            git(self.repo, "switch", "-q", "-C", "feat", "main")

    def test_a_branch_that_github_leaves_open_is_released(self) -> None:
        for reason, github, token, lines in (
            ("may bypass", RulesOfGithub(closing(ONE), {ONE: "always"}), "token", 0),
            ("no answer", RulesOfGithub("<html>", {}), "token", 0),
            ("no token", RulesOfGithub(closing(ONE), {}), None, 1),
        ):
            with self.subTest(reason=reason), on_github(github, token):
                before = git(self.repo, "tag", "--list", "v*").split()

                code, out = self.pkgmgr(*self.release)

                self.assertEqual(code, 0, out)
                self.assertEqual(out.count("GitHub may refuse the push"), lines)
                after = git(self.repo, "tag", "--list", "v*").split()
                self.assertEqual(len(after), len(before) + 1)

    def test_a_dry_run_and_the_two_steps_do_not_ask(self) -> None:
        github = RulesOfGithub(closing(ONE), {ONE: "never"})
        with on_github(github, "token"):
            for argv in (
                (*self.release, "--preview"),
                (*self.release, "--prepare"),
                ("release", "--retry", "--preview"),
            ):
                with self.subTest(argv=argv):
                    _, out = self.pkgmgr(*argv)
                    self.assertEqual(github.asked, [], out)

    def test_a_terminal_is_asked_before_github(self) -> None:
        github = RulesOfGithub(closing(ONE), {ONE: "never"})
        before = self.left_behind()
        for typed, requests in (("n\n", 0), ("y\n", 2)):
            with self.subTest(typed=typed), on_github(github, "token"):
                code, out = self.pkgmgr("release", "patch", "-m", "Fix", typed=typed)

                self.assertEqual((code, len(github.asked)), (1, requests), out)
                self.assertEqual(self.left_behind(), before)


if __name__ == "__main__":
    unittest.main()
