from __future__ import annotations

import os
import tempfile
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from unittest import TestCase, main, skipIf

from pkgmgr.core.credentials.rotation import RotateOptions, Rotation, StateStore

from .fakes import FakeIO

ENTRY = ("pkgmgr:openai", "api.openai.com|-")
PREVIOUS = ("pkgmgr:openai_previous", "api.openai.com|-")
OLD = "old-not-a-secret"
NEW = "new-not-a-secret"
LINE = f"API_OPENAI_KEY={OLD}\n"
DECLINE_REWRITE = (True, True, False)


class TestSweptRoot(TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        self.tmp = Path(tmp.name)
        self.project = self.tmp / "project"
        self.project.mkdir()
        self.env = self.project / ".env"

    def start(self, root: object, confirms: tuple[bool, ...] = ()) -> int:
        """
        Args:
            root: the --root given to start.
            confirms: answers to the confirm prompts, True once used up.

        Returns:
            The exit code of a start with a fresh state file and a keyring
            holding OLD.
        """
        return self.start_of(("llm", "openai"), root, confirms)

    def start_of(
        self,
        credential: tuple[str, str | None],
        root: object,
        confirms: tuple[bool, ...],
    ) -> int:
        self.io = FakeIO(secrets=[NEW], keyring={ENTRY: OLD}, confirms=list(confirms))
        self.store = StateStore(Path(tempfile.mkdtemp(dir=self.tmp)) / "state.json")
        self.rotation = Rotation(self.io, self.store)
        return self.rotation.start(*credential, RotateOptions(root=str(root)))

    def complete(self, **options: object) -> int:
        self.io.clock += timedelta(days=2)
        return self.rotation.complete("llm", "openai", RotateOptions(**options))

    def assert_complete_stops_at(self, path: Path) -> None:
        self.io.said.clear()
        self.assertEqual(self.complete(), 1)
        self.assertTrue(any(str(path) in text for text in self.io.said), self.io.said)
        self.assertIn("--force", " ".join(self.io.said))
        self.assertTrue(self.store.get("llm:openai")["pending"])
        self.assertEqual(self.io.keyring[PREVIOUS], OLD)
        self.assertEqual(self.complete(force=True), 0)

    def test_a_relative_root_is_swept_from_every_directory(self) -> None:
        self.env.write_text(LINE, encoding="utf-8")
        elsewhere = self.tmp / "elsewhere"
        elsewhere.mkdir()
        os.chdir(self.project)
        self.assertEqual(self.start(".", DECLINE_REWRITE), 0)
        os.chdir(elsewhere)
        self.io.confirms = [False]
        self.assertEqual(self.complete(), 1)
        self.assertEqual(self.io.keyring[PREVIOUS], OLD)
        self.assertEqual(self.complete(), 0)
        self.assertEqual(self.env.read_text(encoding="utf-8"), LINE.replace(OLD, NEW))

    def test_an_env_file_that_is_no_text_stops_complete(self) -> None:
        self.env.write_bytes(b"\xff\xfe" + LINE.encode())
        self.assertEqual(self.start(self.project), 0)
        self.assert_complete_stops_at(self.env)

    @skipIf(os.geteuid() == 0, "root reads a mode 0 file")
    def test_an_env_file_without_read_permission_stops_complete(self) -> None:
        self.env.write_text(LINE, encoding="utf-8")
        self.env.chmod(0)
        self.assertEqual(self.start(self.project), 0)
        self.assert_complete_stops_at(self.env)

    @skipIf(os.geteuid() == 0, "root enters every directory")
    def test_a_directory_that_cannot_be_searched_stops_complete(self) -> None:
        locked = self.project / "locked"
        locked.mkdir()
        (locked / ".env").write_text(LINE, encoding="utf-8")
        self.addCleanup(locked.chmod, 0o700)
        for mode in (0o000, 0o400):
            with self.subTest(mode=oct(mode)):
                locked.chmod(mode)
                self.assertEqual(self.start(self.project), 0)
                self.assert_complete_stops_at(locked)

    def test_a_root_that_is_no_directory_stops_before_the_first_step(self) -> None:
        self.env.write_text(LINE, encoding="utf-8")
        for root in (self.env, self.tmp / "missing"):
            for credential in (("llm", "openai"), ("gh-cli", None)):
                with self.subTest(root=root.name, name=credential[0]):
                    self.assertEqual(self.start_of(credential, root, ()), 1)
                    self.assertTrue(any("--root" in text for text in self.io.said))
                    self.assertEqual((self.io.opened, self.io.interactive), ([], []))
                    self.assertEqual(self.io.keyring, {ENTRY: OLD})
                    self.assertFalse(self.store.path.exists())

    def test_a_root_that_vanished_stops_complete_until_another_is_given(self) -> None:
        self.assertEqual(self.start(self.project), 0)
        self.project.rmdir()
        self.assertEqual(self.complete(), 1)
        self.assertEqual(self.io.keyring[PREVIOUS], OLD)
        self.assertEqual(self.complete(root=str(self.tmp)), 0)

    def record_like_an_older_version(self, root: str) -> None:
        entry = self.store.get("llm:openai")
        del entry["refs"]["roots"]
        entry["refs"]["root"] = root
        self.store.put("llm:openai", entry)

    def test_a_relative_root_recorded_by_an_older_version_stops_complete(self) -> None:
        self.assertEqual(self.start(self.project), 0)
        self.record_like_an_older_version(".")
        os.chdir(self.project)
        self.assertEqual(self.complete(), 1)
        self.assertEqual(self.complete(root=str(self.project)), 0)

    def test_a_root_recorded_by_an_older_version_is_still_swept(self) -> None:
        self.env.write_text(LINE, encoding="utf-8")
        self.assertEqual(self.start(self.project, DECLINE_REWRITE), 0)
        self.record_like_an_older_version(str(self.project))
        self.assertEqual(self.complete(), 0)
        self.assertEqual(self.env.read_text(encoding="utf-8"), LINE.replace(OLD, NEW))

    def test_a_restart_asks_for_a_root_when_the_first_one_vanished(self) -> None:
        self.assertEqual(self.start(self.project), 0)
        self.project.rmdir()
        self.io.secrets = ["third-not-a-secret"]
        again = RotateOptions(force=True)
        self.assertEqual(self.rotation.start("llm", "openai", again), 1)
        self.assertEqual(self.io.keyring[ENTRY], NEW)
        elsewhere = replace(again, root=str(self.tmp))
        self.assertEqual(self.rotation.start("llm", "openai", elsewhere), 0)

    def test_a_root_given_to_complete_adds_to_the_recorded_ones(self) -> None:
        second, moved = self.tmp / "second", self.tmp / "moved"
        for folder in (second, moved):
            folder.mkdir()
        self.assertEqual(self.start(self.project), 0)
        self.io.secrets = ["third-not-a-secret"]
        again = RotateOptions(force=True, root=str(second))
        self.assertEqual(self.rotation.start("llm", "openai", again), 0)
        self.project.rmdir()
        env = second / ".env"
        env.write_text(LINE, encoding="utf-8")

        self.assertEqual(self.complete(root=str(moved)), 0)

        self.assertEqual(
            env.read_text(encoding="utf-8"), LINE.replace(OLD, "third-not-a-secret")
        )


if __name__ == "__main__":
    main()
