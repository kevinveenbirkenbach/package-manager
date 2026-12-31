from __future__ import annotations

import os
import shlex
import subprocess
import textwrap
import unittest
from pathlib import Path
from unittest.mock import patch

import yaml

from tests.integration.install._signed_state import SignedStateCase
from tests.integration.install.skills._skill import Skill
from tests.support.cli import run_main
from tests.support.git_sandbox import git
from tests.support.gpg_sandbox import gpg, gpg_home, make_key, needs_gpg
from tests.support.programs import needs_programs

SKILL = Skill("kvb-pkgmgr-pin-key")
FETCH, IMPORT, ENTRY, COPY, COMPARE, CHECK, CLONE = SKILL.blocks("bash")
[PIN] = SKILL.blocks("yaml")
ADDRESS = "https://github.com/me/tool"
CONFIG = """\
# my repositories
repositories:
  - repository: other   # the first one
    account: bob
    provider: github.com
    verified: {gpg_keys: ["0123456789ABCDEF"]}
"""


@needs_gpg
@needs_programs("bash", "curl")
class PinKeyTests(SignedStateCase):
    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.key, cls.fingerprint = make_key(cls.keyring, "alice")
        cls.other, _ = make_key(cls.keyring, "mallory")

    def setUp(self) -> None:
        super().setUp()
        self.config.write_text(CONFIG, encoding="utf-8")
        self.published = self.root / "published.asc"
        keys = gpg(self.keyring, "--armor", "--export", self.key, self.other)
        self.published.write_text(keys, encoding="utf-8")
        temporary = self.root / "tmp"
        temporary.mkdir()
        self.user = {"GNUPGHOME": gpg_home(self.addCleanup), "TMPDIR": str(temporary)}

    def _shell(self, block: str, **values: str) -> str:
        """
        Args:
            block: a code block of the skill.
            values: what stands in place of its words in capital letters.

        Returns:
            What it printed.
        """
        for name, value in values.items():
            block = block.replace(name, value)
        return subprocess.run(
            ["bash", "-euo", "pipefail", "-c", block],
            env={**os.environ, **self.user},
            check=True,
            capture_output=True,
            text=True,
        ).stdout

    def _pkgmgr(self, block: str) -> list[tuple[int, str]]:
        """
        Args:
            block: a code block of the skill, with one command of pkgmgr per line.

        Returns:
            The exit code and the output of each command.
        """
        answers = []
        for line in (
            block.replace("ADDRESS", ADDRESS).replace("NAME", "tool").split("\n")
        ):
            if line:
                with patch.dict(os.environ, self.user):
                    code, out, err = run_main(shlex.split(line)[1:], self.config)
                answers.append((code, out + err))
        return answers

    def _written(self) -> dict[Path, bytes]:
        """
        Returns:
            Every file in the home folder and in the keyring of the person.
        """
        places = (self.root / "home", Path(self.user["GNUPGHOME"]))
        files = [file for place in places for file in place.rglob("*")]
        return {file: file.read_bytes() for file in files if file.is_file()}

    def _fetch(self) -> tuple[str, str]:
        """
        Returns:
            What the person sees of the key, and the folder with it.
        """
        shown = self._shell(FETCH, KEY_ADDRESS=self.published.as_uri())
        return shown, shown.split()[-1]

    def _keys(self) -> str:
        listed = gpg(self.user["GNUPGHOME"], "--with-colons", "--list-keys")
        return " ".join(
            row.split(":")[4] for row in listed.split("\n") if row[:3] == "pub"
        )

    def _pin(self) -> str:
        """
        Returns:
            What the person sees of the change in their config.
        """
        _, fetched = self._fetch()
        self._shell(IMPORT, FETCHED=fetched, FINGERPRINT=self.fingerprint)
        [(_, printed)] = self._pkgmgr(ENTRY)
        self._shell(COPY, FETCHED=fetched)
        entry = printed[printed.index("- provider") : printed.index("[OK]")]
        pin = PIN[PIN.index("  verified") :].replace("KEY", self.fingerprint[-16:])
        with self.config.open("a", encoding="utf-8") as file:
            file.write(textwrap.indent(entry + pin, "  "))
        return self._shell(COMPARE, FETCHED=fetched)

    def test_before_the_yes_the_person_sees_the_fingerprint_and_nothing_is_written(
        self,
    ) -> None:
        before = self._written()

        shown, _ = self._fetch()

        self.assertIn(self.fingerprint, "".join(shown.split()))
        self.assertIn("alice", shown)
        self.assertEqual(self._written(), before)
        steps = SKILL.text.split("\n## ")
        [stop] = [step for step in steps if step.startswith("Step 2")]
        before_the_yes = SKILL.text[: SKILL.text.index(stop)]
        self.assertIn(FETCH, before_the_yes)
        for later in (IMPORT, ENTRY, COPY, PIN, COMPARE, CHECK, CLONE):
            self.assertNotIn(later, before_the_yes)

    def test_only_the_confirmed_key_gets_into_the_keyring(self) -> None:
        _, fetched = self._fetch()
        with self.assertRaises(subprocess.CalledProcessError):
            self._shell(IMPORT, FETCHED=fetched, FINGERPRINT="0" * 40)
        self.assertEqual(self._keys(), "")

        self._shell(IMPORT, FETCHED=fetched, FINGERPRINT=self.fingerprint)

        self.assertEqual(self._keys(), self.key)

    def test_the_entry_is_found_and_nothing_else_in_the_config_changes(self) -> None:
        _place, *changed = self._pin().splitlines()

        self.assertEqual({line[:2] for line in changed}, {"> "})
        [entry] = yaml.safe_load("\n".join(line[2:] for line in changed))
        self.assertEqual(entry["verified"], {"gpg_keys": [self.key]})
        written = self.config.read_text(encoding="utf-8")
        shown, preview = self._pkgmgr(CHECK)
        self.assertEqual((shown[0], preview[0]), (0, 0), shown[1] + preview[1])
        self.assertIn(self.key, shown[1])
        self.assertIn(f"git clone --no-checkout {ADDRESS}.git", preview[1])
        self._pkgmgr(CLONE)
        self.assertEqual(self.config.read_text(encoding="utf-8"), written)

    def test_the_entry_takes_what_the_owner_signed_and_refuses_another_key(
        self,
    ) -> None:
        self._pin()
        signed = self.owner.commit("signed", self.key)
        self.owner.commit("not signed")
        self._publish()

        [(code, said)] = self._pkgmgr(CLONE)

        self.assertEqual(code, 0, said)
        [checkout] = (self.root / "home").rglob("me/tool")
        self.assertEqual(git(str(checkout), "rev-parse", "HEAD"), signed)
        checkout.rename(self.root / "first")
        git(self.owner.repo, "update-ref", "-d", "HEAD")
        self.owner.commit("evil", self.other)
        self._publish()

        [(code, said)] = self._pkgmgr(CLONE)

        self.assertEqual((code, checkout.exists()), (1, False), said)
        self.assertIn(self.other, said)


if __name__ == "__main__":
    unittest.main()
