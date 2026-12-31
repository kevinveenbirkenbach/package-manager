from __future__ import annotations

import os
import shlex
import subprocess
import time
from pathlib import Path
from unittest.mock import patch

from pkgmgr.actions.release.undo import Undo
from tests.integration.repository.test_push_mirror_leases import (
    SignedRemotesCase,
    git,
    ssh_url,
)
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
TYPED = "Typed text"


class ReleaseCase(SignedRemotesCase):
    """
    Attributes:
        uploads: the branch that was checked out at each upload, HEAD when none
            was.
        pinned: the ids of the keys that the config pins for the repository.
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
        self.pinned: list[str] = []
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

    def program(self, name: str, *lines: str) -> Path:
        """
        Args:
            name: the file name of the program.
            lines: its shell code, which starts in the checkout.

        Returns:
            The program.
        """
        path = Path(self.root, name)
        unset = "unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE"
        code = ["#!/bin/sh", unset, f"cd '{self.repo}'", *lines, ""]
        path.write_text("\n".join(code), encoding="utf-8")
        path.chmod(0o700)
        return path

    def hook(self, name: str, *lines: str) -> Path:
        """
        Args:
            name: the hook of git.
            lines: its shell code.

        Returns:
            The hook, which runs from now on.
        """
        path = Path(self.repo, ".git", "hooks", name)
        path.parent.mkdir(exist_ok=True)
        path.write_text("\n".join(["#!/bin/sh", *lines, ""]), encoding="utf-8")
        path.chmod(0o700)
        return path

    def signs_with(self, *lines: str) -> None:
        signer = self.program("signer", *lines)
        git(self.repo, "config", "--global", "gpg.ssh.program", str(signer))

    def assert_nothing_left(self, before: tuple[str, str, str], out: str) -> None:
        self.assertEqual(self.left_behind(), before, out)
        self.assertEqual(self._tip(self.canonical, TAG), "")
        self.assertIn("Nothing of this release is left here.", out)

    def assert_goes_on(self, out: str) -> None:
        code, out = self.go_on(out)

        self.assertEqual(code, 0, out)
        head = git(self.repo, "rev-parse", "HEAD")
        self.assertEqual(self._tip(self.canonical, TAGGED), head)
        self.assertEqual(git(self.repo, "status", "--porcelain"), "")

    def released_files(self) -> list[str]:
        return git(self.repo, "show", "--name-only", "--format=", "HEAD").split()

    def slow_undo(self):
        """
        Returns:
            A patch: what the release takes back begins half a second later.
        """
        take_back = Undo.take_back

        def slow(undo: Undo) -> str:
            time.sleep(0.5)
            return take_back(undo)

        return patch.object(Undo, "take_back", slow)

    def while_editing(self, *lines: str) -> None:
        """
        Args:
            lines: the shell code of what somebody else does in the checkout while
                the editor is open, in which TYPED is written.
        """
        editor = self.program("editor", *lines, f"echo '{TYPED}' > \"$1\"")
        environ = patch.dict(os.environ, {"EDITOR": str(editor)})
        environ.start()
        self.addCleanup(environ.stop)

    def left_behind(self) -> tuple[str, str, str]:
        """
        Returns:
            HEAD, the changed files and the tags of the checkout.
        """
        questions = (("rev-parse", "HEAD"), ("status", "--porcelain"), ("tag",))
        head, files, tags = (git(self.repo, *question) for question in questions)
        return head, files, tags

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
            "verified": {"gpg_keys": self.pinned},
        }
        ctx = context_of([entry], os.path.join(self.root, "base"), self.root)
        code, out, err = run_cli(list(argv), ctx, Terminal(typed) if typed else "")
        return code, out + err

    def run_printed(self, out: str, typed: str = "") -> int:
        """
        Args:
            out: what pkgmgr printed.
            typed: the answer to each question they ask.

        Returns:
            The exit code of the shell commands in it, run as one script from another
            directory.
        """
        starts = ("  git ", "  rm ")
        printed = [line for line in out.splitlines() if line.startswith(starts)]
        return subprocess.run(
            ["sh", "-c", "\n".join(printed)],
            cwd=self.root,
            input=typed * 4096,
            text=True,
            capture_output=True,
            check=False,
        ).returncode

    def go_on(self, out: str) -> tuple[int, str]:
        """
        Args:
            out: what a release printed that stopped.

        Returns:
            What the pkgmgr command at its end returns and prints.
        """
        _, found, command = out.rpartition(f"go on in {self.repo} with:\n  pkgmgr ")
        self.assertTrue(found, out)
        return self.pkgmgr(*shlex.split(command))

    def fork(self) -> str:
        """
        Returns:
            A copy of the canonical repository, to which the checkout pushes from now
            on.
        """
        fork = os.path.join(self.root, "fork.git")
        git(self.root, "clone", "-q", "--bare", self.canonical, fork)
        git(self.repo, "remote", "add", "fork", ssh_url(fork))
        git(self.repo, "config", "remote.pushDefault", "fork")
        return fork

    def fail_on_main(self, *options: str) -> str:
        """
        Args:
            options: further options of the release.

        Returns:
            What a release on main itself prints that a server refuses.
        """
        git(self.repo, "switch", "-q", "main")
        git(self.repo, "merge", "-q", "--ff-only", "feat")
        code, out = self.pkgmgr("release", "patch", "-m", "Fix", "--force", *options)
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

    def assert_uploaded_again_from_the_tag(self) -> None:
        before = [*self.uploads]
        git(self.repo, "switch", "-q", "--detach", "v0.0.1")

        code, out = self.pkgmgr("publish")

        self.assertEqual((code, self.uploads), (0, [*before, "HEAD"]), out)

    def assert_not_released(self) -> None:
        self.assertEqual((self.uploads, self._tip(self.canonical, TAG)), ([], ""))
