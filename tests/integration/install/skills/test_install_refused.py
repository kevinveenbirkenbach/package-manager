from __future__ import annotations

import base64
import os
import re
import shutil
import signal
import unittest
from importlib import resources
from pathlib import Path
from unittest.mock import patch

from tests.integration.install.skills._dead_server import dead_server
from tests.integration.install.skills._refusals import (
    ADDRESS,
    CLONED,
    FRESH,
    LONG_AGO,
    REFRESH,
    SKILL,
    RefusalCase,
)
from tests.integration.install.skills._skill import code_in
from tests.support.git_sandbox import git
from tests.support.gpg_sandbox import (
    gpg,
    make_key_with_subkey,
    needs_gpg,
)
from tests.support.programs import give_away

GITHUB = "B5690EEEBB952194"
WORKERS = "pkgmgr.actions.update.workers"
PULL = "pkgmgr.actions.repository.pull"
SSH_WITH_WORDS = "ls 'gpg_keys must be a list'"


def _named(armored: str, key: str, other: str) -> str:
    """
    Args:
        armored: a signature.
        key: the ID of the key that made it.
        other: the ID of another key.

    Returns:
        The signature, which now names the other key.
    """
    head, body = armored.split("\n\n", 1)
    body, tail = body.split("\n-----", 1)
    raw = base64.b64decode(body.partition("\n=")[0])
    named = raw.replace(bytes.fromhex(key), bytes.fromhex(other))
    return f"{head}\n\n{base64.b64encode(named).decode()}\n-----{tail}"


@needs_gpg
class RefusalTests(RefusalCase):
    def test_entry_without_a_pin(self) -> None:
        self._release()
        for faulty in ([], [int("1234567890123456")]):
            self.entry["verified"] = {"gpg_keys": faulty}
            shutil.rmtree(self.tool, ignore_errors=True)
            self._refused(FRESH)
            self._clone()
            self._refused(CLONED)

    def test_changed_after_signing(self) -> None:
        self._serve(self.key)
        self._serve_instead("commit 0", "commit 1")

        self._refused(FRESH)
        self._clone()
        self._refused(CLONED)

    def test_key_revoked(self) -> None:
        keyring, fingerprint = self._pin_leaver()
        certificate = Path(keyring, "openpgp-revocs.d", f"{fingerprint}.rev")
        text = certificate.read_text(encoding="utf-8")
        gpg(keyring, "--import", stdin=text.replace(":-----", "-----"))

        self._refused(FRESH)
        self._clone()
        self._refused(CLONED)

    def test_key_expired(self) -> None:
        keyring, fingerprint = self._pin_leaver(LONG_AGO)
        expire = ("--quick-set-expire", fingerprint, "20200102T000000")
        gpg(keyring, *f"--{LONG_AGO}".split(), *expire)

        self._refused(FRESH)
        self._clone()
        self._refused(CLONED)

    def test_signature_expired(self) -> None:
        self._pin_leaver(LONG_AGO, "default-sig-expire 1d")

        self._refused(FRESH)
        self._clone()
        self._refused(CLONED)

    def test_signed_by_another_key(self) -> None:
        self._serve(self.other)

        self._refused(FRESH)
        self._clone()
        self._refused(CLONED)
        shutil.rmtree(self.tool)
        self._lead_ssh_nowhere()

        self._refused_after("y\n", ("clone",))

    def test_signed_by_an_unknown_key(self) -> None:
        pinned, subkey = make_key_with_subkey(self.keyring, "owner with a subkey")
        self.owner.commit("by somebody else", self.other)
        self._publish()
        self.entry["verified"] = {"gpg_keys": [pinned]}
        self._use_keyring(pinned)
        self._refused(FRESH)
        self._clone()
        self._refused(CLONED)
        shutil.rmtree(self.tool)

        self._environ(GNUPGHOME=self.keyring)
        self.owner.commit("by the subkey", f"{subkey}!")
        self._publish()
        self._use_keyring()
        self._refused(FRESH)
        self._use_keyring(pinned)
        code, out, err = self.pkgmgr("clone", "tool")
        self.assertEqual(code, 0, out + err)

    def test_another_commit_than_the_pinned_one(self) -> None:
        self._release()
        for more in ({}, {"gpg_keys": [self.key]}):
            self.entry["verified"] = {"commit": "0" * 40, **more}
            shutil.rmtree(self.tool, ignore_errors=True)
            self._refused(FRESH)
            self._clone()
            self._refused(CLONED)

    def test_would_be_a_step_back(self) -> None:
        self._release()
        self.owner.finish_apart("fix", "main", "v1.0.1", self.key)
        self.owner.finish_apart("next", "main", "v1.1.0", self.key)
        self.owner.join("fix")
        self._publish()
        self._clone()
        self.owner.join("next")
        self._publish()

        self._refused(REFRESH)
        self._clone()
        self._refused(CLONED)
        shutil.rmtree(self.tool)
        self._refused(FRESH)

    def test_newer_than_the_signed_version(self) -> None:
        self._release()
        self.owner.finish_apart("next", "main", "v1.1.0", self.key)
        self.owner.commit("later")
        self._publish()
        self._clone()
        self._refused(("install", "update"))
        self.owner.join("next")
        self._publish()
        self._refused(REFRESH)

        self._solved(*CLONED)

    def test_git_missing(self) -> None:
        self._release()
        programs = self.root / "programs"
        programs.mkdir()
        with patch.dict(os.environ, {"PATH": str(programs)}):
            self._refused(FRESH)
            self.tool.mkdir(parents=True)
            self._refused(CLONED)

    def test_gpg_missing(self) -> None:
        self._release()
        programs = self.root / "programs"
        programs.mkdir()
        Path(programs, "git").symlink_to(shutil.which("git"))
        with patch.dict(os.environ, {"PATH": str(programs)}):
            self._refused(FRESH)
            self._clone()
            self._refused(CLONED)

    def test_key_missing(self) -> None:
        self._release()
        self._use_keyring()

        self._refused(FRESH)
        self._clone()
        self._refused(CLONED)

    def test_folder_cannot_be_judged(self) -> None:
        self._release()
        self._clone()
        git(str(self.tool), "replace", "HEAD", "HEAD~1")
        self._refused(CLONED)
        self._solved(*CLONED)
        self.installed.unlink()
        shutil.rmtree(self.base)
        git(str(self.root), "clone", ADDRESS, str(self.base))
        self.tool.mkdir(parents=True)
        self._refused(CLONED)
        shutil.rmtree(self.base)
        self.tool.mkdir(parents=True)
        self._refused(CLONED)
        pinned = self.entry["verified"]
        self.entry["verified"] = {"commit": "0" * 40}
        git(str(self.tool), "init")
        self._refused(("install",))
        self.entry["verified"] = pinned

        self._solved(*CLONED)

    def test_folder_without_its_history(self) -> None:
        released = self._release()
        self.owner.merge("later")
        self._publish()
        self._clone("--depth", "1")
        self._refused(("install",), "--preview")

        self._solved()

        self.assertIn(released, git(str(self.tool), "rev-list", "HEAD"))

    def test_folder_of_another_user(self) -> None:
        self._release()
        self._clone()
        foreign = {"GIT_TEST_ASSUME_DIFFERENT_OWNER": "1", "GIT_CONFIG_NOSYSTEM": "1"}
        with patch.dict(os.environ, foreign):
            self._refused(REFRESH)
        give_away(self, self.tool)

        self._refused(("install",))

    def test_no_signed_version_in_the_folder(self) -> None:
        self._unsigned_checkout()
        self._refused(("install",))
        self._serve(self.key)

        self._solved(*CLONED)

    def test_no_signed_version_yet(self) -> None:
        self._serve("", "")
        only_the_first_line = self._refused(FRESH).partition("Expected")[0]
        self.assertEqual(SKILL.case_of(only_the_first_line).lower(), self._case())
        self._clone()
        self._refused(REFRESH)
        head = git(self.owner.repo, "rev-parse", "HEAD")
        self.entry["verified"] = {"commit": head, "gpg_keys": [self.key]}
        self._refused(CLONED)
        shutil.rmtree(self.tool)
        self._refused(FRESH)
        self.entry["verified"] = {"gpg_keys": [self.key]}
        self._serve(self.other)
        raw = git(self.owner.repo, "cat-file", "commit", "HEAD")
        [signature] = re.findall("-----BEGIN.*SIGNATURE-----", raw, re.DOTALL)
        by_github = _named(signature.replace("\n ", "\n"), self.other, GITHUB)
        self._serve_instead(signature, by_github.replace("\n", "\n "))

        self.assertIn(f"found: {GITHUB}", self._refused(FRESH))

    def _lead_https_to(self, address: str) -> None:
        """
        Args:
            address: what stands in place of https://github.com/ from now on.
        """
        file = self.root / "home" / ".gitconfig"
        known = file.read_text(encoding="utf-8")
        sections = re.split(r"(?m)^(?=\[)", known)
        kept = [part for part in sections if "= https://github.com/\n" not in part]
        led = f'[url "{address}"]\n\tinsteadOf = https://github.com/\n'
        file.write_text("".join([*kept, led]), encoding="utf-8")

    def _lead_ssh_nowhere(self) -> None:
        rewrite = f"url.{self.root}/remotes/.insteadOf"
        git(str(self.root), "config", "--global", "--unset", rewrite)

    def test_address_not_reachable(self) -> None:
        self._release()
        self._clone()
        shutil.rmtree(self.root / "remotes")
        pinned = self.entry["verified"]
        self._environ(GIT_ALLOW_PROTOCOL="file:ssh:http", GIT_TERMINAL_PROMPT="0")
        away = self.root / "away"
        for status in (404, 503, 401):
            with self.subTest(status=status), dead_server(status) as url:
                self._lead_https_to(url)
                self.entry["verified"] = pinned
                self._refused(REFRESH)
                self.tool.rename(away)
                self._refused_after("y\n", ("clone",))
                self._refused(("clone",), "--clone-mode", "https")
                self._refused(("clone",), "--clone-mode", "shallow")
                away.rename(self.tool)
                del self.entry["verified"]
                self._refused(REFRESH)
        wrong = "!printf 'username=me\\npassword=wrong\\n'"
        git(str(self.tool), "config", "credential.helper", wrong)
        with dead_server(401) as url:
            self._lead_https_to(url)
            self._refused(REFRESH)
        self.entry["verified"] = pinned
        for status in (200, 403):
            for said in ("closed for today", "gpg_keys must be a list"):
                with dead_server(status, said) as url:
                    self._lead_https_to(url)
                    self._refused_with_and_without_a_pin()
        self.tool.rename(away)
        with dead_server(200, "using HTTPS from gpg_keys must be a list") as url:
            self._lead_https_to(url)
            self._refused_after("y\n", ("clone",))
        away.rename(self.tool)
        over_ssh = "git@github.com:me/tool.git"
        git(str(self.tool), "remote", "set-url", "origin", over_ssh)
        self._refused(REFRESH)
        self._lead_ssh_nowhere()
        self._environ(GIT_SSH_COMMAND=SSH_WITH_WORDS)

        self._refused(REFRESH)

    def test_no_access_over_ssh(self) -> None:
        self._release()
        self._lead_ssh_nowhere()
        self._refused(FRESH)
        self._environ(GIT_SSH_COMMAND=SSH_WITH_WORDS)
        self._refused(FRESH)

        self._solved(*CLONED)

    def test_faulty_entry(self) -> None:
        self._release()
        self.entry["clone_mode"] = "fast"
        self._refused(FRESH)
        self.entry["clone_mode"] = "https"
        self.entry["provider"] = ""
        self._refused(FRESH)
        self.entry["directory"] = str(self.tool)

        self._refused(FRESH)

    def test_server_took_commits_back(self) -> None:
        self._release()
        self.owner.commit("dropped")
        self._publish()
        self._clone()
        git(self.owner.repo, "reset", "--hard", "v1.0.0")
        self._serve(self.key)
        self._refused(("pull",), "-a", "--rebase")

        self._solved(*CLONED)

    def test_arguments_for_git(self) -> None:
        self._release()
        self._clone()
        self._serve(self.key)
        onto = ("-a", "origin", "-a", "main:main")
        self._refused(("pull",), *onto)
        self._refused(("pull",), "-a", "-fu", *onto)

        self._solved(*CLONED)

    def test_branch_of_your_own(self) -> None:
        self._release()
        self._clone()
        git(str(self.tool), "checkout", "-b", "own")
        self._refused_with_and_without_a_pin()

        self._solved(*CLONED)

    def test_changes_of_your_own(self) -> None:
        self._release()
        self._clone()
        self._serve(self.key)
        Path(self.tool, "state").write_text("own\n", encoding="utf-8")
        self._refused(REFRESH)
        git(str(self.tool), "commit", "-a", "-m", "own")
        self._refused(REFRESH)
        git(str(self.tool), "config", "pull.rebase", "false")

        self._refused(REFRESH)

    def test_only_a_preview(self) -> None:
        self._release()
        self._refused(("install", "update"), "--preview")

        self._solved(*CLONED)

    def test_not_cloned_yet(self) -> None:
        self._release()
        self._refused(("pull",))

        self._solved("pull", "install")

    def test_update_broke_off(self) -> None:
        self._release()
        self.add("other")["verified"] = self.entry["verified"]
        two_at_once = ("other", "--jobs", "2")

        def dies(*_: object) -> None:
            os.kill(os.getpid(), signal.SIGKILL)

        for broken in (dies, MemoryError("full")):
            with patch(f"{WORKERS}.wait_with", side_effect=broken):
                self._refused(("update",), *two_at_once)
        self._clone()
        shutil.copytree(self.tool, self.tool.with_name("other"))
        for step in (f"{WORKERS}.wait_with", f"{PULL}._fetch_and_verify"):
            with patch(step, side_effect=MemoryError("full")):
                self._refused(("pull",), *two_at_once)

        self._solved("install")

    def test_name_not_in_the_config(self) -> None:
        self._release()
        self.repos.append({**self.entry, "provider": "gitlab.com"})
        self._refused((*FRESH, "pull"))
        self.name = "nothing"
        self._refused((*FRESH, "pull"))
        self.name = "https://github.com/me/tool"
        self._refused(("install", "pull", "update"))
        self.name = "github.com/me/tool"
        self._refused(("install", "update"), "--string", "nothing")

        self._solved("clone", *CLONED)

    def test_address_cannot_be_read(self) -> None:
        self._release()
        for typed in (
            "https://github.com/me",
            "https://github.com/me/tool/issues",
            "https://github.com/me/tool?tab=readme",
            "https://me:secret@github.com/me/tool",
            "http://github.com/me/tool",
            "https://github.com:8443/me/tool",
        ):
            self.name = typed
            self._refused(("clone",))
        self.name = "https://github.com/me/tool"

        self._solved("clone")

    def test_other_port_than_in_the_config(self) -> None:
        self._release()
        self.name = "ssh://git@github.com:2222/me/tool.git"
        self._refused(("clone",))
        self.name = "github.com/me/tool"

        self._solved("clone")

    def test_unknown_message(self) -> None:
        self._serve("")
        _, out, _ = self.pkgmgr("install", "tool")
        summary = out[out.index("[pkgmgr]") :]

        self.assertIn("no signed version was found", summary)
        self.assertEqual(SKILL.case_of(summary).lower(), self._case())


class TableTests(unittest.TestCase):
    def test_the_keys_that_pkgmgr_brings_along_are_named(self) -> None:
        keys = resources.files("pkgmgr.config") / "keys"
        brought = {key.name.removesuffix(".asc") for key in keys.iterdir()}
        named = {code for code in code_in(SKILL.text) if len(code) == len(GITHUB)}

        self.assertEqual(brought, {code for code in named if code.isalnum()})

    def test_every_case_is_explained_once_and_has_a_test(self) -> None:
        found = [row[1] for row in SKILL.table("Words in the message")]
        explained = [row[0] for row in SKILL.table("Case")]
        tests = unittest.TestLoader().getTestCaseNames(RefusalTests)

        self.assertCountEqual(explained, set(found))
        self.assertCountEqual(
            [f"test_{case.lower().replace(' ', '_')}" for case in explained], tests
        )

    def test_no_next_step_and_no_command_goes_around_the_check(self) -> None:
        for case, _meaning, step in SKILL.table("Case"):
            with self.subTest(case=case):
                self.assertTrue(step)
                self.assertNotIn("verification", step + SKILL.next_step(case))

    def test_no_code_of_the_skill_goes_around_the_check(self) -> None:
        self.assertNotIn("--no-verification", " ".join(code_in(SKILL.text)))


if __name__ == "__main__":
    unittest.main()
