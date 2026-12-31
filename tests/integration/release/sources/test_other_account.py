from __future__ import annotations

import os
import unittest
from pathlib import Path
from unittest.mock import patch

from pkgmgr.actions.repository._trusted import trusted_env
from tests.integration.release._case import TAG, ReleaseCase, git
from tests.unit.pkgmgr.actions.repository.test_closed_on_github import (
    ONE,
    RulesOfGithub,
    closing,
    on_github,
)

UNIT = Path(__file__).parents[3] / "unit" / "pkgmgr" / "actions" / "repository"
SSH = UNIT / "sign_in" / "ssh_that_greets.sh"
RELEASE = ("release", "patch", "-m", "Fix", "--force")
CLOSE = ("branch", "close", "feat", "--force")


class OtherAccountTests(ReleaseCase):
    def setUp(self) -> None:
        super().setUp()
        Path(self.root, "me").symlink_to(self.root)
        git(self.repo, "config", "--global", "core.sshCommand", str(SSH))
        git(self.repo, "config", "--unset-all", "remote.origin.pushurl")
        url = "git@github.com:me/canonical.git"
        git(self.repo, "config", "remote.origin.url", url)
        one_home = patch.dict(os.environ, {"HOME": trusted_env({})["HOME"]})
        one_home.start()
        self.addCleanup(one_home.stop)

    def _run(
        self, command: tuple[str, ...], right: str, user: object, pusher: str
    ) -> tuple[int, str]:
        """
        Args:
            command: what follows `pkgmgr`.
            right: whether the user of the token may bypass the ruleset.
            user: the login of that user.
            pusher: the account of the ssh key.

        Returns:
            The exit code and what was printed.
        """
        github = RulesOfGithub(closing(ONE), {ONE: right}, user=user)
        account = {"SERVERS": self.root, "PUSHER": pusher}
        with on_github(github, "token"), patch.dict(os.environ, account):
            return self.pkgmgr(*command)

    def _everything(self) -> tuple[object, ...]:
        refs = [git(place, "for-each-ref") for place in (self.repo, self.canonical)]
        return self.branch(), self.left_behind(), *refs

    def test_an_answer_for_the_account_that_pushes_stops_the_release(self) -> None:
        before = self._everything()
        for reason, user, pusher, named in (
            ("the same", "robot", "Robot", "robot"),
            ("no greeting", "robot", "", "robot"),
            ("no login", None, "me", "the account it answered for"),
        ):
            with self.subTest(reason=reason):
                code, out = self._run(RELEASE, "never", user, pusher)

                self.assertEqual((code, self._everything()), (1, before), out)
                self.assertIn("only through a pull request", out)
                self.assertIn(named, out)
                self.assertIn("release --finish", out)

    def test_an_answer_for_another_account_is_named_and_stops_nothing(self) -> None:
        for right, said in (("never", "may not"), ("always", "may")):
            with self.subTest(right=right):
                before = git(self.canonical, "tag", "--list", "v*").split()

                code, out = self._run(RELEASE, right, "robot", "me")

                self.assertEqual(code, 0, out)
                self.assertIn(f"robot {said} bypass that", out)
                self.assertIn("the push goes out as me", out)
                after = git(self.canonical, "tag", "--list", "v*").split()
                self.assertEqual(len(after), len(before) + 1)

    def test_a_push_that_github_refuses_then_publishes_nothing(self) -> None:
        self.refuse("refs/heads/feat", self.canonical)

        code, out = self._run(RELEASE, "never", "robot", "me")

        self.assertEqual((code, self.uploads), (1, []), out)
        self.assertEqual(self._tip(self.canonical, TAG), "")

    def test_a_branch_is_closed_only_when_the_account_that_pushes_may(self) -> None:
        before = self._everything()
        for right in ("never", "always"):
            with self.subTest(right=right):
                code, out = self._run(CLOSE, right, "robot", "me")

                self.assertEqual((code, self._everything()), (1, before), out)
                for named in ("robot", "goes out as me", "branch cleanup"):
                    self.assertIn(named, out)

        code, out = self._run(CLOSE, "always", "me", "me")

        self.assertEqual(code, 0, out)
        self.assertEqual(self._tip(self.canonical, "refs/heads/feat"), "")


if __name__ == "__main__":
    unittest.main()
