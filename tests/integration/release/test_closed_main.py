from __future__ import annotations

import subprocess
import unittest
from pathlib import Path

from tests.integration.release.case import (
    TAG,
    TAGGED,
    PullRequestCase,
    ReleaseCase,
    git,
)
from tests.integration.repository.test_push_mirror_leases import ssh_url

OTHER_URL = "ssh://t@localhost"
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

    def test_commands_that_push_main_stop_before_the_first_change(self) -> None:
        head = git(self.repo, "rev-parse", "HEAD")
        release = ("release", "patch", "-m", "Fix", "--force")
        for branch, way, *argv in (
            ("feat", "--prepare", *release, "--close"),
            ("feat", "branch cleanup", "branch", "close", "feat", "--force"),
            ("main", "--prepare", *release),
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
        self.assertNotIn("git reset", out)


class RefusedMainTests(PullRequestCase):
    def test_a_refused_main_goes_to_no_mirror(self) -> None:
        for url in (ssh_url(self.canonical), OTHER_URL + self.canonical):
            with self.subTest(url=url.partition("@")[0]):
                git(self.repo, "config", "remote.origin.url", url)
                before = git(self.repo, "rev-parse", "HEAD")

                out = self.fail_on_main()

                self.assertIn("git reset --keep", out)
                self.assertEqual(self._tip(self.mirror), self.init)
                self.assertEqual(self._tip(self.mirror, TAG), "")
                git(self.repo, "tag", "-d", "v0.0.1")
                git(self.repo, "reset", "-q", "--hard", before)
                git(self.repo, "switch", "-q", "feat")

    def test_the_release_commit_gets_there_with_the_printed_commands(self) -> None:
        out = self.fail_on_main()

        self.assert_not_released()

        printed = [line for line in out.splitlines() if line.startswith("  git ")]
        script = ["sh", "-c", "\n".join(printed)]
        released = ("rev-parse", "HEAD", "v0.0.1^{commit}")
        before = git(self.repo, *released)
        git(self.canonical, "update-ref", "refs/heads/release", self.init)
        blocked = subprocess.run(script, capture_output=True, check=False)

        self.assertNotEqual(blocked.returncode, 0)
        self.assertEqual(git(self.repo, *released), before)

        git(self.canonical, "update-ref", "-d", "refs/heads/release")
        subprocess.run(script, capture_output=True, check=True)
        squashed = self.land("release/v0.0.1", "main")
        code, out = self.finish()

        self.assertEqual((code, self._tip(self.canonical, TAGGED)), (0, squashed), out)


if __name__ == "__main__":
    unittest.main()
