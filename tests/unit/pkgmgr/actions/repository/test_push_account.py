from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pkgmgr.actions.repository.guards.github_rules import account as guard
from pkgmgr.core.git import run
from pkgmgr.core.remote_provisioning.http.client import HttpResponse
from pkgmgr.core.remote_provisioning.http.errors import HttpError
from tests.support.git_sandbox import git
from tests.support.programs import all_gone, heed_ctrl_c, pressed

SIGN_IN = Path(__file__).with_name("sign_in")
SSH = "git@github.com:me/tool.git"
WEB = "https://github.com/me/tool.git"
USERS = {"token-of-me": "me", "token-of-bot": "bot"}


class UsersOfGithub:
    """
    Attributes:
        asked: how often it was asked for the user of a token.
    """

    def __init__(self) -> None:
        self.asked = 0

    def request_json(
        self, _method: str, _url: str, headers: dict[str, str]
    ) -> HttpResponse:
        self.asked += 1
        token = headers["Authorization"].removeprefix("Bearer ")
        if token not in USERS:
            raise HttpError(status=401, message="Bad credentials")
        return HttpResponse(status=200, text=json.dumps({"login": USERS[token]}))


class PushAccountTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = folder.name
        self.repo = os.path.join(self.home, "repo")
        self.pid = Path(self.home, "pid")
        variables = {"HOME": self.home, "PID_FILE": str(self.pid)}
        for patcher in (
            patch.dict(os.environ, variables),
            patch("pkgmgr.core.git.run._passwd_home", return_value=self.home),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        for name in [name for name in os.environ if name.startswith("GIT_")]:
            del os.environ[name]
        run(["init", "-q", self.repo])
        self.github = UsersOfGithub()

    def _account(self, url: str) -> str:
        return guard.push_account(self.github, url, self.repo)

    def _signs_in_with(self, key: str, program: str) -> None:
        git(self.repo, "config", "--global", key, str(SIGN_IN / program))

    def test_the_ssh_key_shows_the_account(self) -> None:
        self._signs_in_with("core.sshCommand", "ssh_that_greets.sh")
        for greeted, account in (
            ("me", "me"),
            ("me/tool", "the deploy key of me/tool"),
            ("", ""),
        ):
            for url in (SSH, "ssh://git@ssh.github.com:443/me/tool.git"):
                with (
                    self.subTest(greeted=greeted, url=url),
                    patch.dict(os.environ, {"PUSHER": greeted}),
                ):
                    self.assertEqual(self._account(url), account)

    def test_the_password_for_https_shows_the_account(self) -> None:
        self._signs_in_with("credential.helper", "password_helper.sh")
        for url, stored, account in (
            (WEB, "token-of-me", "me"),
            (WEB, "expired", ""),
            (WEB, "", ""),
            (WEB.replace("//", "//me:token-of-bot@"), "token-of-me", "bot"),
        ):
            with (
                self.subTest(url=url, stored=stored),
                patch.dict(os.environ, {"PASSWORD": stored}),
            ):
                self.assertEqual(self._account(url), account)

    def test_a_program_that_never_answers_is_stopped(self) -> None:
        self._signs_in_with("core.sshCommand", "never_answers.sh")
        self._signs_in_with("credential.helper", "never_answers.sh")
        for url in (SSH, WEB):
            with (
                self.subTest(url=url),
                patch.object(guard, "TIMEOUT_S", 1),
            ):
                self.assertEqual(self._account(url), "")

                self.assertTrue(all_gone(self.pid))

    def test_ctrl_c_stops_the_program_that_is_asked(self) -> None:
        heed_ctrl_c(self)
        self._signs_in_with("core.sshCommand", "never_answers.sh")
        self._signs_in_with("credential.helper", "never_answers.sh")
        for url in (SSH, WEB):
            with self.subTest(url=url):
                with pressed(self, self.pid, times=1):
                    self._account(url)
                self.assertTrue(all_gone(self.pid))

    def test_a_checkout_that_signs_in_another_way_makes_it_unknown(self) -> None:
        self._signs_in_with("core.sshCommand", "ssh_that_greets.sh")
        self._signs_in_with("credential.helper", "password_helper.sh")
        other = Path(self.home, "work.config")
        address = "https://github.com"
        for reason, scope, key, value in (
            ("its own ssh command", "--local", "core.sshCommand", "ssh -i work"),
            ("its own user", "--local", f"credential.{address}.username", "work"),
            ("its own program", "--local", "core.askPass", "ask-me"),
            ("its own header", "--local", f"http.{address}/.extraheader", "A: b"),
            ("its folder", "--global", f"includeIf.gitdir:{self.repo}/.path", other),
        ):
            with (
                self.subTest(reason=reason),
                patch.dict(os.environ, {"PUSHER": "me", "PASSWORD": "token-of-me"}),
            ):
                other.write_text("[core]\n\tsshCommand = ssh -i work\n")
                self.assertEqual([self._account(url) for url in (SSH, WEB)], ["me"] * 2)

                git(self.repo, "config", scope, key, str(value))

                self.assertEqual([self._account(url) for url in (SSH, WEB)], [""] * 2)
                git(self.repo, "config", scope, "--unset", key)

    def test_a_key_that_wants_its_passphrase_hides_the_account(self) -> None:
        self._signs_in_with("core.sshCommand", "ssh_that_greets.sh")
        for taken, account in (("work", "me"), ("work home", "")):
            with (
                self.subTest(taken=taken),
                patch.dict(os.environ, {"PUSHER": "me", "KEYS_TAKEN": taken}),
            ):
                self.assertEqual(self._account(SSH), account)

    def test_what_comes_before_the_stored_password_hides_the_account(self) -> None:
        self._signs_in_with("credential.helper", "password_helper.sh")
        with patch.dict(os.environ, {"PASSWORD": "token-of-me"}):
            netrc = Path(self.home, ".netrc")
            netrc.write_text("machine github.com login bot password token-of-bot\n")
            self.assertEqual(self._account(WEB), "")
            netrc.unlink()
            self.assertEqual(self._account(WEB), "me")

            git(self.repo, "config", "--global", "http.extraHeader", "Authorization: x")
            self.assertEqual(self._account(WEB), "")

    def test_an_address_that_git_replaces_makes_it_unknown(self) -> None:
        self._signs_in_with("core.sshCommand", "ssh_that_greets.sh")
        self._signs_in_with("credential.helper", "password_helper.sh")
        hub, key = "https://github.com/", "git@github.com:"
        other = Path(self.home, "work.config")
        other.write_text(f'[url "{hub}"]\n\tpushInsteadOf = {key}\n')
        folder = f"includeIf.gitdir:{self.repo}/.path"
        for name, value, url, account in (
            (f"url.{key}.pushInsteadOf", hub, WEB, ""),
            (f"url.{key}.insteadOf", hub, WEB, ""),
            (f"url.{key}.insteadOf", hub, SSH, "me"),
            (folder, str(other), SSH, ""),
            (folder, str(other), WEB, ""),
        ):
            with (
                self.subTest(name=name, url=url),
                patch.dict(os.environ, {"PUSHER": "me", "PASSWORD": "token-of-me"}),
            ):
                git(self.repo, "config", "--global", name, value)
                self.assertEqual(self._account(url), account)
                git(self.repo, "config", "--global", "--unset", name)

    def test_another_folder_of_the_user_makes_it_unknown(self) -> None:
        self._signs_in_with("credential.helper", "password_helper.sh")
        config = Path(self.home, ".gitconfig").read_text()
        for name, file in (("HOME", ".gitconfig"), ("XDG_CONFIG_HOME", "git/config")):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as folder:
                Path(folder, "git").mkdir()
                Path(folder, file).write_text(config if name == "HOME" else "")
                with patch.dict(os.environ, {name: folder, "PASSWORD": "token-of-me"}):
                    self.assertEqual(self._account(WEB), "")

    def test_another_way_to_sign_in_makes_it_unknown(self) -> None:
        self._signs_in_with("core.sshCommand", "ssh_that_greets.sh")
        with patch.dict(os.environ, {"PUSHER": "me", "GIT_SSH_COMMAND": "ssh -i key"}):
            self.assertEqual(self._account(SSH), "")

        never = str(SIGN_IN / "never_answers.sh")
        git(self.repo, "config", "--local", "core.sshCommand", never)
        with patch.dict(os.environ, {"PUSHER": "me"}):
            self.assertEqual(self._account(SSH), "")

        self.assertFalse(self.pid.exists())

    def test_an_address_that_no_push_takes_is_not_asked(self) -> None:
        for url in ("http://me:token-of-me@github.com/me/tool.git", "git://github.com"):
            with self.subTest(url=url):
                self.assertEqual((self._account(url), self.github.asked), ("", 0))

    def test_an_address_that_ssh_reads_as_an_option_is_not_asked(self) -> None:
        self._signs_in_with("core.sshCommand", "never_answers.sh")
        for url in ("-oUser=me@github.com:me/tool.git", "ssh://-oUser=me@github.com/a"):
            with self.subTest(url=url), patch.object(guard, "TIMEOUT_S", 1):
                self.assertEqual(self._account(url), "")

                self.assertFalse(self.pid.exists())
                self.pid.unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()
