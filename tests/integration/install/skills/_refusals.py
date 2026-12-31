from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import textwrap
from pathlib import Path
from unittest.mock import patch

from tests.integration.install._signed_state import SignedStateCase
from tests.integration.install.skills._skill import Skill, code_in
from tests.support.git_sandbox import git
from tests.support.gpg_sandbox import gpg, gpg_home, make_key

SKILL = Skill("kvb-pkgmgr-install-refused")
ADDRESS = "https://github.com/me/tool.git"
LONG_AGO = "faked-system-time 20200101T000000"


class RefusalCase(SignedStateCase):
    """
    Attributes:
        CASE: the case that every test of the class makes, "" where each test is
            named after its own.
        other: the ID of a key that belongs to somebody else than the owner.
    """

    CASE = ""

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.other, _ = make_key(cls.keyring, "somebody else")

    def _clone(self, *options: str) -> None:
        shutil.rmtree(self.tool, ignore_errors=True)
        git(str(self.root), "clone", *options, ADDRESS, str(self.tool))

    def _environ(self, **values: str) -> None:
        environ = patch.dict(os.environ, values)
        environ.start()
        self.addCleanup(environ.stop)

    def _serve(self, *keys: str) -> None:
        """
        Args:
            keys: the key of each commit on the server, "" for an unsigned one.
        """
        for number, key in enumerate(keys):
            self.owner.commit(f"commit {number}", key)
        self._publish()

    def _serve_instead(self, old: str, new: str) -> None:
        """
        Args:
            old: a part of the newest commit on the server.
            new: what stands there afterwards, without a new signature.
        """
        raw = git(self.owner.repo, "cat-file", "commit", "HEAD")
        file = self.root / "commit"
        file.write_text(raw.replace(old, new) + "\n", encoding="utf-8")
        write = ("hash-object", "-t", "commit", "-w", str(file))
        git(self.owner.repo, "reset", "--hard", git(self.owner.repo, *write))
        self._publish()

    def _use_keyring(self, *keys: str) -> None:
        """
        Args:
            keys: the only keys whose public part the keyring of the user has.
        """
        keyring = gpg_home(self.addCleanup)
        for key in keys:
            gpg(keyring, "--import", stdin=gpg(self.keyring, "--export", "-a", key))
        self._environ(GNUPGHOME=keyring)

    def _pin_leaver(self, *settings: str) -> tuple[str, str]:
        """
        Args:
            settings: lines of gpg.conf that are only there while the key of an
                owner is made and signs the only commit.

        Returns:
            The keyring of this owner and the fingerprint of the key.
        """
        keyring = gpg_home(self.addCleanup)
        self._environ(GNUPGHOME=keyring)
        conf = Path(keyring, "gpg.conf")
        conf.write_text("\n".join(settings), encoding="utf-8")
        key, fingerprint = make_key(keyring, "leaver")
        self.entry["verified"] = {"gpg_keys": [key]}
        self._serve(key)
        conf.unlink()
        return keyring, fingerprint

    def _case(self) -> str:
        named = self._testMethodName.removeprefix("test_").replace("_", " ")
        return self.CASE or named

    def _state(self) -> tuple[str, bool]:
        """
        Returns:
            The branches of the checkout with their commits, "" without any, and
            whether anything of it was installed.
        """
        branches = ""
        if Path(self.tool, ".git").exists():
            anybody = ("-c", "safe.directory=*")
            listed = ("for-each-ref", "--format=%(HEAD)%(objectname)", "refs/heads")
            branches = git(str(self.tool), *anybody, *listed)
        return branches, self.installed.exists()

    def _refused(self, commands: tuple[str, ...], *arguments: str) -> str:
        """
        Args:
            commands: as _refused_after takes them; a question gets a no.
            arguments: what stands behind the name of the repository.

        Returns:
            What the last one printed.
        """
        return self._refused_after("n\n", commands, *arguments)

    def _refused_after(
        self, typed: str, commands: tuple[str, ...], *arguments: str
    ) -> str:
        """
        Args:
            typed: the answer to a question.
            commands: which commands refuse the repository. Each one has to change
                nothing, and its message has to lead to the case of this test.
            arguments: what stands behind the name of the repository.

        Returns:
            What the last one printed.
        """
        said = ""
        for command in commands:
            with self.subTest(command=command, arguments=arguments):
                before = self._state()

                code, out, err = self.pkgmgr(command, "tool", *arguments, typed=typed)

                said = out + err
                self.assertNotEqual(code, 0, said)
                self.assertEqual(self._state(), before, said)
                narrow = textwrap.fill(said, 60, break_long_words=False)
                for shown in (said, narrow):
                    self.assertEqual(SKILL.case_of(shown).lower(), self._case(), shown)
        return said

    def _next_step(self) -> list[str]:
        """
        Returns:
            The code in the next step that the skill names for the case of this test.
        """
        [case] = [
            row[0] for row in SKILL.table("Case") if row[0].lower() == self._case()
        ]
        return code_in(SKILL.next_step(case))

    def _pinned_key(self) -> tuple[int, str]:
        """
        Returns:
            The exit code and the output of the next step, which looks up the key
            of the entry.
        """
        [look] = [line for line in self._next_step() if line.startswith("gpg ")]
        [key] = self.entry["verified"]["gpg_keys"]
        done = subprocess.run(
            [word.replace("KEY", key) for word in shlex.split(look)],
            check=False,
            capture_output=True,
            text=True,
        )
        return done.returncode, done.stdout

    def _solved(self, *commands: str) -> None:
        """
        Args:
            commands: which commands pkgmgr no longer refuses after the next step
                that the skill names for the case of this test.
        """
        for line in self._next_step():
            words = [
                word.replace("FOLDER", str(self.tool)).replace("NAME", "tool")
                for word in shlex.split(line)
            ]
            if words[0] in ("mv", "git"):
                subprocess.run(words, check=True, capture_output=True)
            elif words[0] == "pkgmgr":
                code, out, err = self.pkgmgr(*words[1:])
                self.assertEqual(code, 0, out + err)
        for command in commands:
            with self.subTest(command=command, solved=True):
                code, out, err = self.pkgmgr(command, "tool")
                self.assertEqual(code, 0, out + err)
