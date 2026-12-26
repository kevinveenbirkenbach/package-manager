from __future__ import annotations

import os
import unittest

from tests.integration.cli.unsaved._case import EXCLUDE, UnsavedCase
from tests.integration.repository.test_repository_delete import write
from tests.support.cli import run_cli
from tests.support.git_sandbox import git, git_calls, plant_hook

CONTROL = "\x1b]0;owned\x07"
C1 = "\x9b31m"


def _contents(root: str) -> dict[str, bytes]:
    found = {}
    for top, _, files in os.walk(root):
        for name in files:
            path = os.path.join(top, name)
            with open(path, "rb") as fh:
                found[path] = fh.read()
    return found


class TestWhatItLeavesAlone(UnsavedCase):
    def setUp(self) -> None:
        super().setUp()
        self.path = self._pushed("demo")
        self.linked = self._linked(self.path, ".worktrees/two", "-b", "two")

    def test_looking_changes_no_file(self) -> None:
        write(self.path, "notes.txt")
        write(self.linked, "init.txt", "edited")
        for tree in (self.path, self.linked):
            os.utime(os.path.join(tree, "init.txt"), (1, 1))
        before = _contents(self.path)

        self.assertEqual(self._unsaved()[0], 3)
        self.assertEqual(self._states(), {"demo": "unsaved"})

        self.assertEqual(_contents(self.path), before)
        git(self.path, "status")
        self.assertNotEqual(_contents(self.path), before)

    def test_looking_starts_no_program_of_the_repository(self) -> None:
        git(self.path, "config", "extensions.worktreeConfig", "true")
        traps = {
            self.path: os.path.join(self.root, "main"),
            self.linked: os.path.join(self.root, "linked"),
        }
        self._trap(self.path, traps[self.path], "--local")
        self._trap(self.linked, traps[self.linked], "--worktree")

        self.assertEqual(self._unsaved()[0], 3)
        self.assertEqual(self._states(), {"demo": "unsaved"})

        started = os.listdir(self.root)
        self.assertEqual([n for n in started if n.startswith(("main", "linked"))], [])
        for tree, marker in traps.items():
            git(tree, "add", "init.txt")
            for kind in ("filter", "monitor", "hook"):
                self.assertTrue(os.path.exists(f"{marker}-{kind}"), f"{marker} {kind}")

    def _trap(self, tree: str, marker: str, scope: str) -> None:
        write(tree, ".gitattributes", "* filter=trap\n")
        write(tree, "init.txt", "edited")
        folder, name = os.path.split(marker)
        hooks = os.path.join(folder, f"hooks-of-{name}")
        plant_hook(hooks, "post-index-change", f"{marker}-hook")
        for key, value in (
            ("core.hooksPath", os.path.join(hooks, "hooks")),
            ("core.fsmonitor", f"touch '{marker}-monitor'; false"),
            ("filter.trap.clean", f"touch '{marker}-filter'; cat"),
        ):
            git(tree, "config", scope, key, value)

    def test_looking_needs_no_network(self) -> None:
        self._commit(self.path, "idea.txt")
        near = run_cli(["unsaved"], self.ctx)
        url = "https://nowhere.invalid/demo.git"
        git(self.path, "remote", "set-url", "origin", url)
        with git_calls() as calls:
            self.assertEqual(run_cli(["unsaved"], self.ctx), near)
        started = {args[0] for args, _ in calls}
        self.assertEqual(started & {"fetch", "ls-remote", "remote", "pull"}, set())

    def test_the_content_of_a_secret_is_not_printed(self) -> None:
        write(self.path, EXCLUDE, ".env\nkeys/\n.worktrees/\n")
        write(self.path, ".env", "PASSWORD=hunter2")
        write(self.path, "keys/id_rsa", "hunter2")
        for argv in ((), ("--json",)):
            with self.subTest(argv=argv):
                code, out, err = run_cli(["unsaved", *argv], self.ctx)
                self.assertEqual(code, 3)
                self.assertIn(".env", out)
                self.assertIn("keys/id_rsa", out)
                self.assertNotIn("hunter2", out + err)

    def test_the_variables_of_the_caller_choose_no_other_repository(self) -> None:
        write(self.path, "init.txt", "edited")
        git(self.path, "stash", "push")
        clean = self._pushed("clean")
        os.environ["GIT_COMMON_DIR"] = os.path.join(clean, ".git")
        self.assertEqual(self._states(), {"demo": "unsaved", "clean": "clean"})


class TestForeignNames(UnsavedCase):
    def test_a_name_does_not_steer_the_terminal(self) -> None:
        files = self._pushed("files")
        write(files, EXCLUDE, "ignored/\n")
        write(files, f"new{CONTROL}\n.txt")
        write(files, f"ignored/{CONTROL}/.env")
        write(files, "init.txt", "edited")
        branches = self._pushed("branches")
        git(branches, "checkout", "-b", f"idea{C1}")
        self._commit(branches, "idea.txt")
        folder = os.path.join(self.root, f"two{CONTROL}")
        write(self._linked(branches, folder, "--detach"), "notes.txt")
        broken = self._pushed("broken")
        git(broken, "config", "core.filemode", f"{C1}bad")

        for argv in ((), ("--json",)):
            with self.subTest(argv=argv):
                code, out, err = run_cli(["unsaved", *argv], self.ctx)
                self.assertEqual((code, err), (1, ""))
                self.assertTrue(out.replace("\n", "").isprintable())
                for name in ("new", "\\n.txt", ".env", "idea", "two", "bad"):
                    self.assertIn(name, out)
        files_found = self._json()["files"]["places"][0]["losses"][0]
        self.assertIn(f"new{CONTROL}\n.txt", files_found["names"])


if __name__ == "__main__":
    unittest.main()
