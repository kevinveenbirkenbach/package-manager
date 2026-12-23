from __future__ import annotations

import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from pkgmgr.core.credentials.rotation import (
    RotateOptions,
    Rotation,
    RotationError,
    StateStore,
)
from pkgmgr.core.credentials.rotation.handlers.docker import TOKEN_URLS
from pkgmgr.core.credentials.rotation.handlers.gpg import (
    GITHUB_GPG_KEYS,
    newest_fingerprint,
)
from pkgmgr.core.credentials.rotation.io import RunResult

from .fakes import FakeIO, assert_never_leaked

OLD_FPR = "A" * 40
NEW_FPR = "B" * 40
LISTING = (
    "sec:u:255:22:AAAA:1700000000::::::scESC:\n"
    f"fpr:::::::::{OLD_FPR}:\n"
    "ssb:u:255:18:CCCC:1700000000:::::e:\n"
    f"fpr:::::::::{'C' * 40}:\n"
    "sec:u:255:22:BBBB:1765000000::::::scESC:\n"
    f"fpr:::::::::{NEW_FPR}:\n"
)
NEXT_FPR = "D" * 40
NEXT_LISTING = (
    f"{LISTING}sec:u:255:22:DDDD:1766000000::::::scESC:\nfpr:::::::::{NEXT_FPR}:\n"
)
SECRET = "registry-token-value"
SSH_AUTHENTICATED = 1
SSH_REFUSED = 255
GITHUB_SSH_KEYS = ("gh", "api", "user/keys?per_page=100")


class KeyTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.state_path = self.tmp / "credentials.json"
        self.store = StateStore(self.state_path)

    def tearDown(self) -> None:
        self._tmp.cleanup()


class TestSsh(KeyTestCase):
    def _io(self, ssh_code: int, *added: dict) -> FakeIO:
        keys = [
            {"id": 42, "key": "ssh-ed25519 AAAAOLD", "title": "laptop"},
            {"id": 7, "key": "ssh-ed25519 AAAAOTHER", "title": "server"},
            *added,
        ]
        return FakeIO(
            responses={GITHUB_SSH_KEYS: RunResult(0, json.dumps(keys))},
            interactive_codes={("ssh", "-T"): ssh_code},
        )

    def _options(self, **extra) -> RotateOptions:
        old = self.tmp / "old.pub"
        old.write_text("ssh-ed25519 AAAAOLD me@host\n", encoding="utf-8")
        return RotateOptions(
            key_path=str(self.tmp / "new_key"), old_key=str(old), **extra
        )

    def test_generates_uploads_verifies_and_deletes_the_matching_old_key(self) -> None:
        io = self._io(SSH_AUTHENTICATED)
        rotation = Rotation(io, self.store)
        self.assertEqual(rotation.start("ssh", None, self._options()), 0)
        new = str(self.tmp / "new_key")
        self.assertEqual(
            io.interactive[0][:5], ["ssh-keygen", "-t", "ed25519", "-f", new]
        )
        self.assertEqual(io.commands("gh", "ssh-key", "add")[0].argv[3], f"{new}.pub")
        self.assertIn(
            ["ssh", "-T", "-i", new, "-o", "IdentitiesOnly=yes", "git@github.com"],
            io.interactive,
        )
        self.assertEqual(self.store.get("ssh")["refs"]["old_key_id"], 42)
        self.assertEqual(rotation.complete("ssh", None, RotateOptions(force=True)), 0)
        self.assertEqual(
            io.commands("gh", "ssh-key", "delete")[0].argv,
            ["gh", "ssh-key", "delete", "42", "--yes"],
        )

    def test_complete_ends_only_when_github_lost_the_old_key(self) -> None:
        for number, (left, code) in enumerate((([42], 1), ([7], 0))):
            with self.subTest(left=left):
                io = self._io(SSH_AUTHENTICATED)
                rotation = Rotation(io, StateStore(self.tmp / f"{number}.json"))
                self.assertEqual(rotation.start("ssh", None, self._options()), 0)
                keys = json.dumps([{"id": number} for number in left])
                io.responses[GITHUB_SSH_KEYS] = RunResult(0, keys)
                io.responses[("gh", "ssh-key", "delete")] = RunResult(1, "")

                done = rotation.complete("ssh", None, RotateOptions(force=True))

                self.assertEqual(done, code)
                self.assertEqual(rotation.store.get("ssh")["pending"], bool(code))

    def test_refused_ssh_login_fails_verification(self) -> None:
        self.assertEqual(
            Rotation(self._io(SSH_REFUSED), self.store).start(
                "ssh", None, self._options()
            ),
            1,
        )

    def test_existing_key_path_is_never_overwritten(self) -> None:
        (self.tmp / "new_key").write_text("x", encoding="utf-8")
        io = self._io(SSH_AUTHENTICATED)
        self.assertEqual(
            Rotation(io, self.store).start("ssh", None, self._options()), 1
        )
        self.assertEqual(io.interactive, [])

    def _restarted(self, io: FakeIO, **first_start) -> Rotation:
        options = self._options()
        rotation = Rotation(io, self.store)
        self.assertEqual(
            rotation.start("ssh", None, replace(options, **first_start)), 0
        )
        again = replace(options, key_path=str(self.tmp / "next_key"), force=True)
        self.assertEqual(rotation.start("ssh", None, again), 0)
        return rotation

    def test_forced_restart_deletes_the_old_key_the_first_start_missed(self) -> None:
        io = self._io(SSH_AUTHENTICATED)
        rotation = self._restarted(io, old_key=str(self.tmp / "missing.pub"))
        self.assertEqual(rotation.complete("ssh", None, RotateOptions(force=True)), 0)
        deleted = [call.argv[3] for call in io.commands("gh", "ssh-key", "delete")]
        self.assertEqual(deleted, ["42"])

    def test_forced_restart_names_the_key_of_the_abandoned_start(self) -> None:
        first = str(self.tmp / "first_key")
        Path(f"{first}.pub").write_text("ssh-ed25519 AAAAFIRST me\n", encoding="utf-8")
        added = {"id": 43, "key": "ssh-ed25519 AAAAFIRST", "title": "pkgmgr"}
        io = self._io(SSH_AUTHENTICATED, added)
        self.store.put("ssh", {"pending": True, "refs": {"key_path": first}})
        options = replace(self._options(), force=True)
        self.assertEqual(Rotation(io, self.store).start("ssh", None, options), 0)
        self.assertTrue(
            any(first in text and "gh ssh-key delete 43" in text for text in io.said)
        )

    def test_forced_restart_names_an_abandoned_key_that_is_gone_from_disk(self) -> None:
        io = self._io(SSH_AUTHENTICATED)
        self._restarted(io)
        first = str(self.tmp / "new_key")
        self.assertTrue(
            any(first in text and "gh ssh-key list" in text for text in io.said)
        )


class TestGpg(KeyTestCase):
    def _io(self) -> FakeIO:
        return FakeIO(
            answers=[""],
            responses={
                ("git", "config", "--global", "user.signingkey"): RunResult(
                    0, OLD_FPR + "\n"
                ),
                ("git", "config", "--global", "user.name"): RunResult(0, "Ada\n"),
                ("git", "config", "--global", "user.email"): RunResult(
                    0, "ada@example.org\n"
                ),
                ("gpg", "--list-secret-keys"): RunResult(0, LISTING),
                ("gpg", "--armor", "--export"): RunResult(0, "PUBLIC KEY BLOCK"),
                ("gh", "api", GITHUB_GPG_KEYS): RunResult(
                    0, json.dumps([{"id": 1, "key_id": OLD_FPR[-16:]}])
                ),
            },
        )

    def test_newest_fingerprint_picks_the_latest_primary_key(self) -> None:
        self.assertEqual(newest_fingerprint(LISTING), NEW_FPR)
        self.assertIsNone(newest_fingerprint(""))

    def test_generates_uploads_switches_and_revokes_the_old_key(self) -> None:
        io = self._io()
        rotation = Rotation(io, self.store)
        self.assertEqual(rotation.start("gpg", None, RotateOptions()), 0)
        self.assertEqual(
            io.interactive[0][:3], ["gpg", "--quick-gen-key", "Ada <ada@example.org>"]
        )
        self.assertEqual(
            io.commands("gh", "gpg-key", "add")[0].stdin, "PUBLIC KEY BLOCK"
        )
        self.assertTrue(
            io.commands("git", "config", "--global", "user.signingkey", NEW_FPR)
        )
        self.assertTrue(io.commands("git", "-C"))
        self.assertTrue(
            any("commit" in argv and "-S" in argv for argv in io.interactive)
        )
        self.assertEqual(rotation.complete("gpg", None, RotateOptions(force=True)), 0)
        self.assertTrue(
            any(argv[-2:] == ["--gen-revoke", OLD_FPR] for argv in io.interactive)
        )
        self.assertTrue(io.commands("gpg", "--import"))
        self.assertEqual(
            io.commands("gh", "gpg-key", "delete")[0].argv[3], OLD_FPR[-16:]
        )

    def _abandoned_start(self) -> tuple[FakeIO, Rotation]:
        io = self._io()
        io.interactive_codes[("git", "-C")] = 1
        rotation = Rotation(io, self.store)
        self.assertEqual(rotation.start("gpg", None, RotateOptions()), 1)
        return io, rotation

    def test_forced_restart_keeps_the_original_old_fingerprint(self) -> None:
        io, rotation = self._abandoned_start()
        io.responses[("git", "config", "--global", "user.signingkey")] = RunResult(
            0, NEW_FPR + "\n"
        )
        io.interactive_codes.clear()
        self.assertEqual(rotation.start("gpg", None, RotateOptions(force=True)), 0)
        self.assertIn(f"  {NEW_FPR} is not on GitHub; nothing deleted.", io.said)
        self.assertEqual(self.store.get("gpg")["refs"]["old_fingerprint"], OLD_FPR)
        self.assertEqual(rotation.complete("gpg", None, RotateOptions(force=True)), 0)
        revoked = [argv[-1] for argv in io.interactive if "--gen-revoke" in argv]
        self.assertEqual(revoked, [OLD_FPR])
        self.assertEqual(
            io.commands("gh", "gpg-key", "delete")[0].argv[3], OLD_FPR[-16:]
        )

    def test_forced_restart_deletes_the_abandoned_new_key_on_github(self) -> None:
        io, rotation = self._abandoned_start()
        io.interactive_codes.clear()
        io.responses[("gpg", "--list-secret-keys")] = RunResult(0, NEXT_LISTING)
        io.responses[("gh", "api", GITHUB_GPG_KEYS)] = RunResult(
            0, json.dumps([{"id": 9, "key_id": NEW_FPR[-16:]}])
        )
        self.assertEqual(rotation.start("gpg", None, RotateOptions(force=True)), 0)
        argvs = [call.argv for call in io.calls]
        adds = [
            i for i, argv in enumerate(argvs) if argv[:3] == ["gh", "gpg-key", "add"]
        ]
        deleted = argvs.index(["gh", "gpg-key", "delete", NEW_FPR[-16:], "--yes"])
        self.assertTrue(adds[0] < deleted < adds[1])
        self.assertEqual(len(io.commands("gh", "gpg-key", "delete")), 1)
        self.assertEqual(self.store.get("gpg")["refs"]["new_fingerprint"], NEXT_FPR)
        self.assertIn(f"  Deleted {NEW_FPR} from GitHub.", io.said)

    def _started(self, io: FakeIO) -> Rotation:
        rotation = Rotation(io, self.store)
        self.assertEqual(rotation.start("gpg", None, RotateOptions()), 0)
        return rotation

    @staticmethod
    def _revocations(io: FakeIO) -> int:
        return sum("--gen-revoke" in argv for argv in io.interactive)

    def test_forced_restart_takes_the_abandoned_key_for_no_old_one(self) -> None:
        signing_key = ("git", "config", "--global", "user.signingkey")
        io = self._io()
        io.responses[signing_key] = RunResult(0, "")
        rotation = self._started(io)
        io.responses[signing_key] = RunResult(0, NEW_FPR + "\n")
        io.responses[("gpg", "--list-secret-keys")] = RunResult(0, NEXT_LISTING)
        self.assertEqual(rotation.start("gpg", None, RotateOptions(force=True)), 0)
        self.assertEqual(rotation.complete("gpg", None, RotateOptions(force=True)), 0)
        self.assertEqual(self._revocations(io), 0)

    def test_complete_finishes_when_github_does_not_hold_the_old_key(self) -> None:
        io = self._io()
        io.responses[("gh", "api", GITHUB_GPG_KEYS)] = RunResult(0, "[]")
        io.responses[("gh", "gpg-key", "delete")] = RunResult(1, "")
        rotation = self._started(io)
        self.assertEqual(rotation.complete("gpg", None, RotateOptions(force=True)), 0)
        self.assertEqual(self._revocations(io), 1)
        self.assertFalse(self.store.get("gpg")["pending"])

    def test_complete_deletes_the_key_that_holds_the_old_signing_subkey(self) -> None:
        subkey = "E" * 40
        held = {"key_id": OLD_FPR[-16:], "subkeys": [{"key_id": subkey[-16:]}]}
        io = self._io()
        io.responses[("git", "config", "--global", "user.signingkey")] = RunResult(
            0, f"{subkey}!\n"
        )
        io.responses[("gh", "api", GITHUB_GPG_KEYS)] = RunResult(0, json.dumps([held]))
        rotation = self._started(io)
        self.assertEqual(rotation.complete("gpg", None, RotateOptions(force=True)), 0)
        self.assertEqual(
            io.commands("gh", "gpg-key", "delete")[0].argv[3], OLD_FPR[-16:]
        )

    def test_complete_revokes_nothing_before_github_answers(self) -> None:
        io = self._io()
        rotation = self._started(io)
        io.responses[("gh", "api", GITHUB_GPG_KEYS)] = RunResult(1, "")
        self.assertEqual(rotation.complete("gpg", None, RotateOptions(force=True)), 1)
        self.assertEqual(self._revocations(io), 0)


class TestDocker(KeyTestCase):
    def test_login_reads_the_token_from_stdin(self) -> None:
        io = FakeIO(answers=["ada"], secrets=[SECRET])
        rotation = Rotation(io, self.store)
        self.assertEqual(rotation.start("docker", "ghcr.io", RotateOptions()), 0)
        login = io.commands("docker", "login", "ghcr.io", "--username")[0]
        self.assertEqual((login.argv[-1], login.stdin), ("--password-stdin", SECRET))
        self.assertEqual(io.commands("docker", "login", "ghcr.io")[-1].stdin, "")
        self.assertEqual(
            rotation.complete("docker", "ghcr.io", RotateOptions(force=True)), 0
        )
        self.assertEqual(io.opened, [TOKEN_URLS["ghcr.io"]] * 2)
        assert_never_leaked(self, io, SECRET, self.state_path)

    def test_unknown_registry_is_refused(self) -> None:
        with self.assertRaises(RotationError):
            Rotation(FakeIO(), self.store).start("docker", "quay.io", RotateOptions())


class TestClaude(KeyTestCase):
    def test_status_command_verifies(self) -> None:
        io = FakeIO()
        self.assertEqual(
            Rotation(io, self.store).start("claude", None, RotateOptions()), 0
        )
        self.assertTrue(io.commands("claude", "auth", "status"))

    def test_missing_status_command_falls_back_to_the_operator(self) -> None:
        io = FakeIO(
            responses={("claude", "auth", "status"): RunResult(127, "")},
            confirms=[True, True, False],
        )
        self.assertEqual(
            Rotation(io, self.store).start("claude", None, RotateOptions()), 1
        )


if __name__ == "__main__":
    unittest.main()
