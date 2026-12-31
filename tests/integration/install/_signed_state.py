from __future__ import annotations

import os
import shutil
from itertools import product
from pathlib import Path
from unittest.mock import patch

from tests.support.git_sandbox import AUTHOR, git
from tests.support.gpg_sandbox import SignedHistory, gpg_home, make_key
from tests.support.mirrors import MirrorCase

SWITCHES = (
    (),
    ("--no-verification",),
    ("--silent",),
    ("--silent", "--no-verification"),
)
MAKEFILE = "install:\n\tcat state >> $(HOME)/installed\n"


class SignedStateCase(MirrorCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.keyring = gpg_home(cls.addClassCleanup)
        cls.key, _ = make_key(cls.keyring, "owner")

    def setUp(self) -> None:
        super().setUp()
        environ = patch.dict(os.environ, {**AUTHOR, "GNUPGHOME": self.keyring})
        environ.start()
        self.addCleanup(environ.stop)
        rewrite = f"url.file://{self.root}/remotes/.insteadOf"
        git(str(self.root), "config", "--global", rewrite, "https://github.com/")
        self.entry = self.add("tool")
        self.entry["verified"] = {"gpg_keys": [self.key]}
        self.serve("tool")
        self.owner = SignedHistory(str(self.root / "owner"))
        remote = str(self.root / "remotes" / "me" / "tool.git")
        git(self.owner.repo, "remote", "add", "origin", remote)
        Path(self.owner.repo, "Makefile").write_text(MAKEFILE, encoding="utf-8")
        self.tool = self.base / "github.com" / "me" / "tool"
        self.installed = self.root / "home" / "installed"

    def _publish(self) -> None:
        git(self.owner.repo, "push", "--force", "origin", "main")
        git(self.owner.repo, "push", "--force", "origin", "--tags")

    def _release(self) -> str:
        """
        Returns:
            The hash of a merge with the signed tag v1.0.0, below which the owner
            signed nothing.
        """
        self.owner.commit("start")
        merged = self.owner.merge("feature")
        self.owner.tag("v1.0.0", self.key)
        self._publish()
        return merged

    def _unsigned_checkout(self) -> str:
        """
        Returns:
            The commit of a checkout of which nothing is signed, with a newer one
            on the server.
        """
        self.owner.commit("start")
        self._publish()
        git(str(self.root), "clone", "https://github.com/me/tool.git", str(self.tool))
        self.owner.commit("later")
        self._publish()
        return self._head()

    def _head(self) -> str:
        return git(str(self.tool), "rev-parse", "HEAD")

    def _again(self, *argv: str) -> tuple[int, str, str]:
        shutil.rmtree(self.tool, ignore_errors=True)
        return self.pkgmgr(*argv)

    def _refresh_to(self, commit: str) -> str:
        """
        Args:
            commit: where the checkout has to be after `pull` and after `update`.

        Returns:
            What `pull` printed.
        """
        said = []
        for command in ("pull", "update"):
            code, out, _ = self.pkgmgr(command, "tool")
            self.assertEqual((code, self._head()), (0, commit), out)
            said.append(out)
        return said[0]

    def _stays_at(self, commit: str, commands: tuple[str, ...], reason: str) -> None:
        """
        Args:
            commit: where the checkout has to stay.
            commands: what is run, with every combination of SWITCHES it knows.
            reason: what each of them has to say.
        """
        for command, switches in product(commands, SWITCHES):
            if command == "pull" and "--silent" in switches:
                continue
            with self.subTest(command=command, switches=switches):
                code, out, err = self.pkgmgr(command, "tool", *switches, typed="y\ny\n")

                self.assertEqual((code, self._head()), (1, commit))
                self.assertIn(reason, out + err)
                self.assertNotIn("[y/N]", out)
                self.assertFalse(self.installed.exists())

    def _spy(self) -> Path:
        """
        Returns:
            The file that appears when git checks out a commit whose attributes
            ask for the filter `spy`.
        """
        marker = self.root / "smudged"
        smudge = f"touch {marker}; cat"
        git(str(self.root), "config", "--global", "filter.spy.smudge", smudge)
        attributes = Path(self.owner.repo, ".gitattributes")
        attributes.write_text("* filter=spy\n", encoding="utf-8")
        return marker

    def _swap(self, old: str) -> str:
        """
        Args:
            old: The hash of v1.0.0, which a merge without a signature names as its
                first parent; the second one lies above v1.1.0.

        Returns:
            The hash of v1.1.0.
        """
        newest = self.owner.commit("second", self.key)
        self.owner.tag("v1.1.0", self.key)
        self.owner.commit("later")
        git(self.owner.repo, "branch", "-m", "main", "ahead")
        git(self.owner.repo, "checkout", "-b", "main", old)
        git(self.owner.repo, "merge", "--no-ff", "-m", "Merge", "ahead")
        self._publish()
        return newest
