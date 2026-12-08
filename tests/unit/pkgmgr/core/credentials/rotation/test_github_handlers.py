from __future__ import annotations

import json
import os
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock

from pkgmgr.core.credentials.rotation import (
    RotateOptions,
    Rotation,
    RotationError,
    StateStore,
)
from pkgmgr.core.credentials.rotation.io import RunResult

from .fakes import FakeIO, assert_never_leaked

OLD_GHO = "gho_" + "o" * 36
NEW_GHO = "gho_" + "n" * 36
SECRET = "new-secret-value-123"
PEM_LABEL = "RSA " + "PRIVATE KEY"
PEM = f"-----BEGIN {PEM_LABEL}-----\nPEMBODYSECRET\n-----END {PEM_LABEL}-----\n"
AFTER_START = "2026-12-07T10:00:30Z"
BEFORE_START = "2026-12-06T09:00:00Z"


def secret_list(*names: str, updated: str) -> RunResult:
    return RunResult(0, json.dumps([{"name": name, "updatedAt": updated} for name in names]))


class HandlerTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.state_path = self.tmp / "state" / "credentials.json"
        self.store = StateStore(self.state_path)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def write(self, relative: str, text: str) -> Path:
        path = self.tmp / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path


class TestGhCli(HandlerTestCase):
    def _io(self, **kwargs) -> FakeIO:
        tokens = [RunResult(0, OLD_GHO + "\n"), RunResult(0, NEW_GHO + "\n")]
        return FakeIO(responses={("gh", "auth", "token"): tokens}, **kwargs)

    def test_start_revokes_first_logs_in_and_rewrites_env_files(self) -> None:
        env = self.write("root/w1/.env", f"NIX_CONFIG=access-tokens = github.com={OLD_GHO}\n")
        io = self._io()
        code = Rotation(io, self.store).start("gh-cli", None, RotateOptions(root=str(self.tmp / "root")))
        self.assertEqual(code, 0)
        self.assertIn("https://github.com/settings/applications", io.opened)
        self.assertIn(["gh", "auth", "login", "--web", "--hostname", "github.com"], io.interactive)
        self.assertIn(NEW_GHO, env.read_text(encoding="utf-8"))
        self.assertTrue(any("1 stale line(s) in 1 file(s)" in text for text in io.said))
        self.assertEqual(len(io.commands("gh", "auth", "status")), 1)
        for value in (OLD_GHO, NEW_GHO):
            assert_never_leaked(self, io, value, self.state_path)

    def test_declined_revoke_never_logs_in(self) -> None:
        io = self._io(confirms=[False, False])
        self.assertEqual(Rotation(io, self.store).start("gh-cli", None, RotateOptions()), 1)
        self.assertEqual(io.interactive, [])

    def test_declined_rewrite_leaves_files_and_complete_refuses(self) -> None:
        env = self.write("root/.env", f"T={OLD_GHO}\n")
        io = self._io(confirms=[True, True, False])
        rotation = Rotation(io, self.store)
        rotation.start("gh-cli", None, RotateOptions(root=str(self.tmp / "root"), grace_hours=1))
        self.assertIn(OLD_GHO, env.read_text(encoding="utf-8"))
        io.clock += timedelta(hours=2)
        io.confirms = [False]
        self.assertEqual(rotation.complete("gh-cli", None, RotateOptions()), 1)
        self.assertTrue(self.store.get("gh-cli")["pending"])
        self.assertEqual(rotation.complete("gh-cli", None, RotateOptions()), 0)
        self.assertNotIn(OLD_GHO, env.read_text(encoding="utf-8"))


class TestGithubSecret(HandlerTestCase):
    def test_sets_value_via_stdin_in_every_repo_and_verifies(self) -> None:
        listing = secret_list("DOCKERHUB_TOKEN", updated=AFTER_START)
        io = FakeIO(secrets=[SECRET], responses={("gh", "secret", "list"): listing})
        options = RotateOptions(repos=("o/a", "o/b"))
        self.assertEqual(Rotation(io, self.store).start("github-secret", "DOCKERHUB_TOKEN", options), 0)
        sets = io.commands("gh", "secret", "set")
        self.assertEqual([call.argv[-1] for call in sets], ["o/a", "o/b"])
        self.assertEqual({call.stdin for call in sets}, {SECRET})
        self.assertIn("https://app.docker.com/settings/personal-access-tokens", io.opened)
        self.assertEqual(self.store.get("github-secret:DOCKERHUB_TOKEN")["refs"]["repos"], ["o/a", "o/b"])
        assert_never_leaked(self, io, SECRET, self.state_path)

    def test_old_timestamp_fails_verification(self) -> None:
        listing = secret_list("SCORECARD_TOKEN", updated=BEFORE_START)
        io = FakeIO(secrets=[SECRET], responses={("gh", "secret", "list"): listing})
        options = RotateOptions(repos=("o/a",))
        self.assertEqual(Rotation(io, self.store).start("github-secret", "SCORECARD_TOKEN", options), 1)
        self.assertIsNone(self.store.get("github-secret:SCORECARD_TOKEN")["verified_at"])

    def test_needs_a_repo_and_a_valid_name(self) -> None:
        io = FakeIO(secrets=[SECRET])
        self.assertEqual(Rotation(io, self.store).start("github-secret", "X_TOKEN", RotateOptions()), 1)
        self.assertEqual(io.secrets, [SECRET])
        with self.assertRaises(RotationError):
            Rotation(io, self.store).start("github-secret", "lower-case", RotateOptions(repos=("o/a",)))

    def test_unknown_name_is_confirmed_by_hand_and_completes(self) -> None:
        listing = secret_list("X_TOKEN", updated=AFTER_START)
        io = FakeIO(secrets=[SECRET], responses={("gh", "secret", "list"): listing})
        rotation = Rotation(io, self.store)
        self.assertEqual(rotation.start("github-secret", "X_TOKEN", RotateOptions(repos=("o/a",))), 0)
        self.assertEqual(io.opened, [])
        self.assertEqual(rotation.complete("github-secret", "X_TOKEN", RotateOptions(force=True)), 0)

    def test_app_key_reads_pem_file_and_sets_both_secrets(self) -> None:
        pem = self.write("key.pem", PEM)
        listing = secret_list("BOT_APP_CLIENT_ID", "BOT_APP_PRIVATE_KEY", updated=AFTER_START)
        io = FakeIO(answers=["Iv23liAbc", str(pem)], responses={("gh", "secret", "list"): listing})
        options = RotateOptions(repos=("o/core",), app_url="https://github.com/organizations/o/settings/apps/bot")
        self.assertEqual(Rotation(io, self.store).start("github-secret", "BOT_APP_PRIVATE_KEY", options), 0)
        stdin = {call.argv[3]: call.stdin for call in io.commands("gh", "secret", "set")}
        self.assertEqual(stdin, {"BOT_APP_CLIENT_ID": "Iv23liAbc", "BOT_APP_PRIVATE_KEY": PEM})
        self.assertIn(options.app_url, io.opened)
        assert_never_leaked(self, io, "PEMBODYSECRET", self.state_path)

    def test_app_key_rejects_a_bad_client_id(self) -> None:
        io = FakeIO(answers=["not a client id"])
        code = Rotation(io, self.store).start("github-secret", "BOT_APP_PRIVATE_KEY", RotateOptions(repos=("o/a",)))
        self.assertEqual(code, 1)
        self.assertEqual(io.commands("gh", "secret", "set"), [])


class TestPkgmgrToken(HandlerTestCase):
    def test_token_reaches_gh_only_through_the_child_env(self) -> None:
        io = FakeIO(secrets=[SECRET])
        with mock.patch.dict(os.environ, {"PKGMGR_TOKEN": "x"}, clear=False):
            self.assertEqual(Rotation(io, self.store).start("pkgmgr-token", None, RotateOptions()), 0)
        self.assertEqual(io.keyring[("pkgmgr:github", "github.com|-")], SECRET)
        calls = io.commands("gh", "api", "user")
        self.assertEqual([call.env for call in calls], [{"GH_TOKEN": SECRET}])
        self.assertTrue(any("PKGMGR_TOKEN" in text for text in io.said))
        assert_never_leaked(self, io, SECRET, self.state_path)

    def test_rejected_token_fails_verification(self) -> None:
        io = FakeIO(secrets=[SECRET], responses={("gh", "api", "user"): RunResult(1, "")})
        self.assertEqual(Rotation(io, self.store).start("pkgmgr-token", None, RotateOptions()), 1)


class TestLlm(HandlerTestCase):
    def test_keyring_secret_and_env_files_follow_the_new_key(self) -> None:
        env = self.write("root/.env", "INFINITO_API_OPENAI_KEY=old-key\nAPI_OPENAI_KEY=old-key\n")
        listing = secret_list("API_OPENAI_KEY", updated=AFTER_START)
        io = FakeIO(secrets=[SECRET], responses={("gh", "secret", "list"): listing})
        io.keyring[("pkgmgr:openai", "api.openai.com|-")] = "old-key"
        rotation = Rotation(io, self.store)
        options = RotateOptions(repos=("o/core",), root=str(self.tmp / "root"))
        self.assertEqual(rotation.start("llm", "openai", options), 0)
        self.assertEqual(io.keyring[("pkgmgr:openai", "api.openai.com|-")], SECRET)
        self.assertEqual(io.keyring[("pkgmgr:openai_previous", "api.openai.com|-")], "old-key")
        self.assertEqual([c.stdin for c in io.commands("gh", "secret", "set", "API_OPENAI_KEY")], [SECRET])
        self.assertEqual(env.read_text(encoding="utf-8").count(SECRET), 2)
        self.assertIn("https://platform.openai.com/api-keys", io.opened)
        self.assertEqual(rotation.complete("llm", "openai", RotateOptions(force=True)), 0)
        self.assertNotIn(("pkgmgr:openai_previous", "api.openai.com|-"), io.keyring)
        assert_never_leaked(self, io, SECRET, self.state_path)
        assert_never_leaked(self, io, "old-key", self.state_path)


if __name__ == "__main__":
    unittest.main()
