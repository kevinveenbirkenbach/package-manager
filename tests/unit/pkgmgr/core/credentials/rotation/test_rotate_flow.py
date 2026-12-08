from __future__ import annotations

import tempfile
import unittest
from datetime import timedelta
from pathlib import Path

from pkgmgr.core.credentials.rotation import (
    RotateOptions,
    Rotation,
    RotationError,
    StateStore,
)
from pkgmgr.core.credentials.rotation.rotate import stamp_name

from .fakes import FakeIO, assert_never_leaked

PYPI = ("pkgmgr:pypi", "pypi.org|-")
PYPI_PREVIOUS = ("pkgmgr:pypi_previous", "pypi.org|-")
OLD = "pypi-old-token-value"
NEW = "pypi-new-token-value"


class TestRotationFlow(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.state_path = Path(self._tmp.name) / "credentials.json"
        self.store = StateStore(self.state_path)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _io(self, **kwargs) -> FakeIO:
        io = FakeIO(**kwargs)
        io.keyring[PYPI] = OLD
        return io

    def test_start_keeps_previous_stores_new_and_records_no_value(self) -> None:
        io = self._io(secrets=[NEW])
        code = Rotation(io, self.store).start("pypi", None, RotateOptions(grace_hours=2))
        self.assertEqual(code, 0)
        self.assertEqual(io.keyring[PYPI], NEW)
        self.assertEqual(io.keyring[PYPI_PREVIOUS], OLD)
        self.assertIn("https://pypi.org/manage/account/token/", io.opened)
        entry = self.store.get("pypi")
        self.assertTrue(entry["pending"])
        self.assertEqual(entry["grace_until"], (io.clock + timedelta(hours=2)).isoformat())
        self.assertIsNotNone(entry["verified_at"])
        assert_never_leaked(self, io, NEW, self.state_path)
        assert_never_leaked(self, io, OLD, self.state_path)

    def test_second_start_refused_while_pending_unless_forced(self) -> None:
        Rotation(self._io(secrets=[NEW]), self.store).start("pypi", None, RotateOptions())
        io = self._io(secrets=["third-value"])
        self.assertEqual(Rotation(io, self.store).start("pypi", None, RotateOptions()), 1)
        self.assertEqual(io.secrets, ["third-value"])
        self.assertEqual(Rotation(io, self.store).start("pypi", None, RotateOptions(force=True)), 0)

    def test_complete_refused_inside_grace_then_stamps(self) -> None:
        io = self._io(secrets=[NEW])
        rotation = Rotation(io, self.store)
        rotation.start("pypi", None, RotateOptions(grace_hours=1))
        self.assertEqual(rotation.complete("pypi", None, RotateOptions()), 1)
        self.assertIn(PYPI_PREVIOUS, io.keyring)
        io.clock += timedelta(hours=1, seconds=1)
        self.assertEqual(rotation.complete("pypi", None, RotateOptions()), 0)
        self.assertNotIn(PYPI_PREVIOUS, io.keyring)
        entry = self.store.get("pypi")
        self.assertFalse(entry["pending"])
        self.assertEqual(entry["last_rotated"], io.clock.isoformat())
        self.assertIn(f"PYPI_LAST_ROTATED={io.clock.isoformat()}", io.said[-1])
        assert_never_leaked(self, io, NEW, self.state_path)

    def test_complete_with_force_skips_the_grace_window(self) -> None:
        rotation = Rotation(self._io(secrets=[NEW]), self.store)
        rotation.start("pypi", None, RotateOptions())
        self.assertEqual(rotation.complete("pypi", None, RotateOptions(force=True)), 0)

    def test_complete_without_pending_rotation_is_refused(self) -> None:
        self.assertEqual(Rotation(self._io(), self.store).complete("pypi", None, RotateOptions()), 1)

    def test_aborted_step_writes_no_state_and_shows_undo(self) -> None:
        io = self._io(secrets=[NEW], confirms=[False, False])
        self.assertEqual(Rotation(io, self.store).start("pypi", None, RotateOptions()), 1)
        self.assertFalse(self.state_path.exists())
        self.assertEqual(io.keyring[PYPI], OLD)
        self.assertTrue(any(text.startswith("Undo:") for text in io.said))

    def test_verify_fails_when_keyring_changed_after_start(self) -> None:
        io = self._io(secrets=[NEW])
        rotation = Rotation(io, self.store)
        rotation.start("pypi", None, RotateOptions())
        io.keyring[PYPI] = "someone-else"
        self.assertEqual(rotation.verify("pypi", None, RotateOptions()), 1)
        self.assertIsNone(self.store.get("pypi")["verified_at"])

    def test_rows_show_never_pending_and_rotated(self) -> None:
        io = self._io(secrets=[NEW])
        rotation = Rotation(io, self.store)
        def pypi_row() -> dict:
            return {row["name"]: row for row in rotation.rows()}["pypi"]

        names = [row["name"] for row in rotation.rows()]
        self.assertIn("github-secret <NAME>", names)
        self.assertEqual((pypi_row()["last_rotated"], pypi_row()["state"]), (None, "idle"))
        rotation.start("pypi", None, RotateOptions(grace_hours=1))
        self.assertTrue(pypi_row()["pending"])
        self.assertTrue(pypi_row()["state"].startswith("pending, complete from"))
        io.clock += timedelta(hours=2)
        self.assertEqual(pypi_row()["state"], "pending, complete due")

    def test_unknown_credential_and_bad_target_raise(self) -> None:
        rotation = Rotation(self._io(), self.store)
        with self.assertRaises(RotationError):
            rotation.start("nope", None, RotateOptions())
        with self.assertRaises(RotationError):
            rotation.start("pypi", "extra", RotateOptions())
        with self.assertRaises(RotationError):
            rotation.start("llm", "mistral", RotateOptions())
        with self.assertRaises(RotationError):
            rotation.start("github-secret", None, RotateOptions())

    def test_stamp_name_is_an_env_style_key(self) -> None:
        self.assertEqual(stamp_name("github-secret:DOCKERHUB_TOKEN"), "GITHUB_SECRET_DOCKERHUB_TOKEN_LAST_ROTATED")


if __name__ == "__main__":
    unittest.main()
