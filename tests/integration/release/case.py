from __future__ import annotations

import os
import subprocess
from pathlib import Path
from unittest.mock import patch

from tests.integration.repository.test_push_mirror_leases import SignedRemotesCase, git
from tests.support.cli import Terminal, context_of, run_cli

PYPROJECT = '[project]\nname = "proj"\nversion = "0.0.0"\n'
DYNAMIC = """[project]
name = "proj"
dynamic = ["version"]

[tool.setuptools.dynamic]
version = {attr = "proj.__version__"}
"""
PYPI = "https://pypi.org/project/proj/"
TAG = "refs/tags/v0.0.1"
TAGGED = f"{TAG}^{{commit}}"
TEXT = "### Notes\n\nFix"


class ReleaseCase(SignedRemotesCase):
    """
    Attributes:
        uploads: the branch that was checked out at each upload, HEAD when none
            was.
    """

    def setUp(self) -> None:
        super().setUp()
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.repo)
        git(self.repo, "switch", "-q", "-c", "feat")
        for name, text in (
            ("pyproject.toml", PYPROJECT),
            ("CHANGELOG.md", "# Changelog\n"),
            ("MIRRORS", f"pypi {PYPI}\n"),
        ):
            Path(self.repo, name).write_text(text, encoding="utf-8")
            git(self.repo, "add", name)
        git(self.repo, "commit", "-q", "-S", "-m", "project")
        git(self.repo, "push", "-q", "-u", "origin", "feat")
        self.uploads: list[str] = []
        upload = patch(
            "pkgmgr.actions.publish.workflow._upload",
            side_effect=lambda *_args: self.uploads.append(self.branch()),
        )
        upload.start()
        self.addCleanup(upload.stop)

    def branch(self) -> str:
        return git(self.repo, "rev-parse", "--abbrev-ref", "HEAD")

    def refuse(self, ref: str, server: str) -> Path:
        """
        Args:
            ref: what the server refuses to change from now on.
            server: the canonical repository or the mirror.

        Returns:
            The hook that does it.
        """
        hook = Path(server, "hooks", "update")
        hook.parent.mkdir(exist_ok=True)
        hook.write_text(f'#!/bin/sh\n[ "$1" != {ref} ]\n', encoding="utf-8")
        hook.chmod(0o700)
        return hook

    def pkgmgr(self, *argv: str, typed: str | None = None) -> tuple[int, str]:
        """
        Args:
            argv: what follows `pkgmgr`.
            typed: what the user types at a terminal, None without one.

        Returns:
            The exit code and everything printed.
        """
        entry = {
            "provider": "github.com",
            "account": "me",
            "repository": "proj",
            "directory": self.repo,
        }
        ctx = context_of([entry], os.path.join(self.root, "base"), self.root)
        code, out, err = run_cli(list(argv), ctx, Terminal(typed) if typed else "")
        return code, out + err

    def run_printed(self, out: str) -> int:
        """
        Args:
            out: what pkgmgr printed.

        Returns:
            The exit code of the git commands in it, run as one script.
        """
        printed = [line for line in out.splitlines() if line.startswith("  git ")]
        script = ["sh", "-c", "\n".join(printed)]
        return subprocess.run(script, capture_output=True, check=False).returncode

    def fail_on_main(self) -> str:
        """
        Returns:
            What a release on main itself prints that a server refuses.
        """
        git(self.repo, "switch", "-q", "main")
        git(self.repo, "merge", "-q", "--ff-only", "feat")
        code, out = self.pkgmgr("release", "patch", "-m", "Fix", "--force")
        self.assertEqual(code, 1, out)
        return out


class PullRequestCase(ReleaseCase):
    def setUp(self) -> None:
        super().setUp()
        self.refuse("refs/heads/main", self.canonical)

    def prepare(self, *options: str) -> tuple[int, str]:
        return self.pkgmgr("release", "patch", "-m", TEXT, "--prepare", *options)

    def finish(self, *options: str, typed: str | None = None) -> tuple[int, str]:
        return self.pkgmgr("release", "--finish", *options, typed=typed)

    def commit(self) -> None:
        git(self.repo, "commit", "-q", "-S", "-m", "change")

    def land(self, branch: str, *parents: str) -> str:
        """
        Args:
            branch: the branch of a pull request, on the server already.
            parents: the parents of the commit that the server makes of it: main
                and the branch for a merge, main alone for a squash, none when
                it takes the commits as they are.

        Returns:
            The new tip of the main branch of the server, with the old one
            checked out here.
        """
        tip = branch
        if parents:
            named = [part for parent in parents for part in ("-p", parent)]
            tree = f"{branch}^{{tree}}"
            tip = git(self.canonical, "commit-tree", tree, *named, "-m", "web")
        git(self.canonical, "update-ref", "refs/heads/main", tip)
        git(self.repo, "switch", "-q", "main")
        return self._tip(self.canonical)

    def merge(self) -> str:
        git(self.repo, "push", "-q", "origin", "feat")
        return self.land("feat", "main", "feat")

    def merge_prepared(self) -> str:
        code, out = self.prepare()
        self.assertEqual(code, 0, out)
        self.commit()
        return self.merge()

    def assert_not_released(self) -> None:
        self.assertEqual((self.uploads, self._tip(self.canonical, TAG)), ([], ""))
