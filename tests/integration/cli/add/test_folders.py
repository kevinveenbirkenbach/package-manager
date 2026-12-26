from __future__ import annotations

import os
import unittest
from pathlib import Path

from tests.integration.cli.add._case import AddCase
from tests.support.git_sandbox import git, plant_hook


class FolderTests(AddCase):
    def test_a_folder_stays_where_it_is(self) -> None:
        old = self._folder("old/my one", "git@github.com:alice/one.git")
        usual = self._folder(
            "Repositories/github.com/alice/two", "https://github.com/alice/two"
        )

        code, out, _ = self._add(old, usual)

        self.assertEqual(code, 0)
        self.assertIn("stays in ~/old/my one", out)
        self.assertIn("2 added, 0 known, 0 left out.", out)
        one, two = self._entries()
        self.assertEqual(one["directory"], str(old))
        self.assertNotIn("directory", two)
        for name, folder in (("one", old), ("two", usual)):
            self.assertEqual(self._run("path", name)[1], f"{folder}\n")

    def test_an_existing_folder_is_read(self) -> None:
        self._folder("Repositories/github.com/alice/fork", "git@github.com:bob/tool")
        os.chdir(self.base)

        self.assertEqual(self._add("github.com/alice/fork")[0], 0)

        entry = self._entries()[0]
        self.assertEqual((entry["account"], entry["repository"]), ("bob", "tool"))

    def _bad_folders(self) -> dict[str, Path]:
        """
        Returns:
            One thing that is left out for each reason.
        """
        old = self.home / "old"
        main = self._folder("main", "git@github.com:alice/main.git")
        git(str(main), "commit", "--allow-empty", "-m", "init")
        git(str(main), "worktree", "add", "-b", "topic", str(old / "linked"))
        git(str(self.root), "init", "--bare", str(old / "bare"))
        (main / "sub").mkdir()
        (old / "plain").mkdir()
        (old / "file").write_text("", encoding="utf-8")
        (old / "link").symlink_to("nowhere")
        return {
            "is no folder": old / "file",
            "is no folder ": old / "link",
            "is no git repository": old / "plain",
            "without a working copy": old / "bare",
            "is a linked worktree": old / "linked",
            "lies inside the repository ~/main": main / "sub",
            "has no remote origin": self._folder("old/alone"),
            "neither an https nor a git@ address": self._folder("old/local", "/srv/x"),
            "is refused": self._folder("old/http", "http://github.com/alice/http"),
        }

    def test_one_bad_folder_does_not_stop_the_others(self) -> None:
        good = self._folder("old/good", "git@github.com:alice/good.git")

        for reason, folder in self._bad_folders().items():
            with self.subTest(reason=reason):
                self.config.unlink(missing_ok=True)

                code, out, _ = self._add(folder, good)

                self.assertEqual(code, 1)
                named, told = out.splitlines()[1:3]
                self.assertTrue(named.endswith(f"/{folder.name}"), named)
                self.assertIn(reason.strip(), told)
                self.assertEqual([e["repository"] for e in self._entries()], ["good"])

    def test_a_folder_takes_no_known_place(self) -> None:
        folder = self._folder("old/tool", "https://github.com/shipped/tool.git")
        before = self._run("config", "show", "tool")

        code, out, _ = self._add(folder)

        self.assertEqual(code, 1)
        self.assertIn("~/Repositories/github.com/shipped/tool", out)
        self.assertEqual(self._run("config", "show", "tool"), before)
        self.assertEqual(self._entries(), [])

    def test_two_clones_of_one_repository_get_one_place(self) -> None:
        folders = [
            self._folder(f"old/{name}", "git@github.com:alice/one.git")
            for name in ("first", "second")
        ]

        code, out, _ = self._add(*folders)

        self.assertEqual(code, 1)
        self.assertIn("is known at ~/old/first", out)
        self.assertEqual([e["directory"] for e in self._entries()], [str(folders[0])])

    def test_adding_twice_is_no_fault(self) -> None:
        folder = self._folder("old/one", "git@github.com:alice/one.git")
        items = (folder, "https://github.com/alice/two", "github.com/shipped/tool")
        self.assertEqual(self._add(*items)[0], 0)
        before = self.config.read_bytes()

        code, out, _ = self._add(*items)

        self.assertEqual(code, 0)
        self.assertIn("0 added, 3 known, 0 left out.", out)
        self.assertEqual(self.config.read_bytes(), before)

    def test_reading_a_folder_starts_no_program(self) -> None:
        folder = self._folder("old/one", "git@github.com:alice/one.git")
        started = self.root / "started"
        plant_hook(str(self.root), "program", str(started))
        program = self.root / "hooks" / "program"
        for key in (
            "core.fsmonitor",
            "core.sshCommand",
            "core.pager",
            "diff.external",
            "credential.helper",
            "gpg.program",
        ):
            git(str(folder), "config", key, str(program))
        (folder / "file").write_text("", encoding="utf-8")
        git(str(folder), "add", "file")
        git(str(folder), "status")
        self.assertTrue(started.exists())
        started.unlink()

        self.assertEqual(self._add(folder)[0], 0)

        self.assertEqual(len(self._entries()), 1)
        self.assertFalse(started.exists())


class NoPinTests(AddCase):
    def test_new_entries_hold_no_pin_and_no_alias(self) -> None:
        work = self._serve("ssh", "alice/found")
        found = self._clone_of("alice/found")
        git(str(self.root), "clone", "git@github.com:alice/found.git", str(found))

        self.assertEqual(self._run("config", "init")[0], 0)
        self.assertEqual(self._add("https://github.com/alice/named")[0], 0)

        for entry in self._entries():
            self.assertFalse({"verified", "alias"} & set(entry), entry)
        newest = self._publish(work)
        self.assertEqual(self._run("pull", "found")[0], 0)
        self.assertEqual(git(str(found), "rev-parse", "HEAD"), newest)


if __name__ == "__main__":
    unittest.main()
