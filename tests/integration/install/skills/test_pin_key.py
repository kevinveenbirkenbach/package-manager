from __future__ import annotations

import os
import shlex
import shutil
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
[BACK] = [
    code for code in SKILL.code_below("Lines without a mark") if code.startswith("cp ")
]
ADDRESS = "https://github.com/me/tool"
CONFIG = """\
# my repositories
repositories:
  - repository: other   # the first one
    account: bob
    provider: github.com
    verified: {gpg_keys: ["0123456789ABCDEF"]}
"""
ENTRY_BEFORE = """\
# my repositories
repositories:
  - repository: Tool   # mine
    account: me
    provider: github.com
OLD_PIN    description: what I need
  # the last one
  - {provider: github.com, account: bob, repository: other}
"""
OLD_PINS = (
    "",
    '    verified: {gpg_keys: ["0123456789ABCDEF"]}\n',
    f'    verified:\n      commit: {"0" * 40}\n      gpg_keys: ["0123456789ABCDEF"]\n',
)
BRACES = (
    "repositories:\n"
    "- {provider: github.com, account: me, repository: tool, clone_mode: https}\n"
)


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
        self.temporary = self.root / "tmp"
        self.temporary.mkdir()
        self.user = {
            "GNUPGHOME": gpg_home(self.addCleanup),
            "TMPDIR": str(self.temporary),
        }
        self.pin = PIN[PIN.index("  verified") :].replace("KEY", self.fingerprint[-16:])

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
        top = "repositories:\n"
        new = top + textwrap.indent(entry + self.pin, "  ")
        before = self.config.read_text(encoding="utf-8") or top
        self.config.write_text(before.replace(top, new), encoding="utf-8")
        return self._shell(COMPARE, FETCHED=fetched)

    def _replaced(self, before: str, after: str) -> list[str]:
        """
        Args:
            before: the config with an entry of the repository.
            after: the same with the new pin.

        Returns:
            The lines of the old config that the person sees as changed.
        """
        self.config.write_text(before, encoding="utf-8")
        _, fetched = self._fetch()
        [(code, said)] = self._pkgmgr(ENTRY)
        self.assertEqual((code, "- provider" in said), (0, False), said)
        self._shell(COPY, FETCHED=fetched)
        self.config.write_text(after, encoding="utf-8")
        changed = self._shell(COMPARE, FETCHED=fetched).splitlines()
        return [line[2:] for line in changed if line.startswith("< ")]

    def _pinned(self) -> dict[str, object]:
        """
        Returns:
            The entry as `pkgmgr config show` prints it.
        """
        (code, shown), (previewed, preview) = self._pkgmgr(CHECK)
        self.assertEqual((code, previewed), (0, 0), shown + preview)
        self.assertIn("me/tool.git", preview.lower())
        lines = [line for line in shown.split("\n") if line.startswith("  ")]
        return yaml.safe_load("\n".join(lines))

    def test_before_the_yes_the_person_sees_the_fingerprint_and_nothing_is_written(
        self,
    ) -> None:
        before = self._written()

        shown, fetched = self._fetch()

        self.assertIn(self.fingerprint, "".join(shown.split()))
        self.assertIn("alice", shown)
        self.assertEqual(self._written(), before)
        self.assertEqual(list(self.temporary.iterdir()), [Path(fetched)])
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
        changed = self._pin().splitlines()[1:]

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

    def test_a_config_that_is_not_there_yet_begins_empty(self) -> None:
        shutil.rmtree(self.config.parent)

        changed = self._pin().splitlines()[1:]

        written = [f"> {line}" for line in self.config.read_text().splitlines()]
        self.assertEqual(changed, written)
        self.assertEqual(self._pinned()["verified"], {"gpg_keys": [self.key]})

    def test_an_entry_of_the_repository_gets_the_pin_in_place_of_an_old_one(
        self,
    ) -> None:
        new = textwrap.indent(self.pin, "  ")
        for old in OLD_PINS:
            with self.subTest(old=old):
                before = ENTRY_BEFORE.replace("OLD_PIN", old)

                lost = self._replaced(before, ENTRY_BEFORE.replace("OLD_PIN", new))

                self.assertEqual(set(lost) - set(old.splitlines()), set())
                entry = self._pinned()
                self.assertEqual(entry["verified"], {"gpg_keys": [self.key]})
                self.assertEqual(entry["description"], "what I need")

    def test_an_entry_in_braces_gets_the_pin_inside_of_them(self) -> None:
        pin = f', verified: {{gpg_keys: ["{self.key}"]}}}}'

        lost = self._replaced(BRACES, BRACES.replace("}", pin))

        self.assertEqual(lost, BRACES.splitlines()[1:])
        entry = self._pinned()
        self.assertEqual(entry["verified"], {"gpg_keys": [self.key]})
        self.assertEqual(entry["clone_mode"], "https")

    def test_a_list_in_brackets_gets_the_entry_and_keeps_the_others(self) -> None:
        before = (
            "repositories: [{provider: github.com, account: bob, repository: other}]\n"
        )
        new = (
            "{provider: github.com, account: me, repository: tool, "
            f'verified: {{gpg_keys: ["{self.key}"]}}}}'
        )
        self.config.write_text(before, encoding="utf-8")
        _, fetched = self._fetch()
        self._shell(COPY, FETCHED=fetched)
        self.config.write_text(before.replace("[", f"[{new}, "), encoding="utf-8")

        changed = self._shell(COMPARE, FETCHED=fetched).splitlines()

        lost = [line for line in changed if line.startswith("< ")]
        self.assertEqual(lost, [f"< {before.strip()}"])
        self.assertEqual(self._pinned()["verified"], {"gpg_keys": [self.key]})
        [(code, shown)] = self._pkgmgr("pkgmgr config show 'github.com/bob/other'")
        self.assertEqual((code, "bob" in shown), (0, True), shown)

    def test_an_entry_of_a_default_file_gets_the_pin_in_the_user_config(self) -> None:
        default = self.config.parent / "mine.yml"
        default.write_text(BRACES, encoding="utf-8")
        new = PIN.replace("OWNER", "me").replace("NAME", "tool")
        new = textwrap.indent(new.replace("KEY", self.key), "  ")
        top = "repositories:\n"

        lost = self._replaced(CONFIG, CONFIG.replace(top, top + new))

        self.assertEqual(lost, [])
        entry = self._pinned()
        self.assertEqual(entry["verified"], {"gpg_keys": [self.key]})
        self.assertEqual(entry["clone_mode"], "https")
        self.assertEqual(default.read_text(encoding="utf-8"), BRACES)

    def test_a_config_that_a_program_wrote_anew_is_seen_and_put_back(self) -> None:
        _, fetched = self._fetch()
        self._shell(COPY, FETCHED=fetched)
        self.config.write_text(yaml.safe_dump(yaml.safe_load(CONFIG)), encoding="utf-8")

        changed = self._shell(COMPARE, FETCHED=fetched).splitlines()

        self.assertIn("< # my repositories", changed)
        self._shell(BACK, FETCHED=fetched)
        self.assertEqual(self.config.read_text(encoding="utf-8"), CONFIG)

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
