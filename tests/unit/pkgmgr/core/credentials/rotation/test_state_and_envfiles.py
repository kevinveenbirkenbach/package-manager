from __future__ import annotations

import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pkgmgr.core.credentials.rotation import envfiles
from pkgmgr.core.credentials.rotation.state import (
    StateStore,
    default_state_path,
    digest,
)

OLD_GHO = "gho_" + "o" * 36
NEW_GHO = "gho_" + "n" * 36


class TestState(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_digest_is_a_short_sha256_prefix(self) -> None:
        self.assertRegex(digest("value"), r"^sha256:[0-9a-f]{12}$")
        self.assertNotEqual(digest("a"), digest("b"))

    def test_state_path_follows_xdg_state_home(self) -> None:
        with mock.patch.dict(os.environ, {"XDG_STATE_HOME": str(self.root)}):
            self.assertEqual(default_state_path(), self.root / "pkgmgr" / "credentials.json")

    def test_store_round_trips_with_private_modes(self) -> None:
        path = self.root / "state" / "pkgmgr" / "credentials.json"
        store = StateStore(path)
        self.assertEqual(store.get("pypi"), {})
        store.put("pypi", {"pending": True})
        store.put("ssh", {"pending": False})
        self.assertEqual(store.get("pypi"), {"pending": True})
        self.assertEqual(set(store.load()), {"pypi", "ssh"})
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(path.parent.stat().st_mode), 0o700)


class TestEnvFiles(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _write(self, relative: str, text: str) -> Path:
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def test_finds_only_env_and_custom_env_outside_git(self) -> None:
        self._write("a/.env", "X=1\n")
        self._write("b/custom.env", "X=1\n")
        self._write("c/other.env", "X=1\n")
        self._write(".git/.env", "X=1\n")
        found = [path.relative_to(self.root).as_posix() for path in envfiles.find_env_files(self.root)]
        self.assertEqual(found, ["a/.env", "b/custom.env"])

    def test_gho_sweep_counts_and_rewrites_only_stale_lines(self) -> None:
        stale = self._write("w1/.env", f'NIX_CONFIG="access-tokens = github.com={OLD_GHO}"\nA=1\n')
        self._write("w2/custom.env", f"NIX_GITHUB_TOKEN={NEW_GHO}\n")
        os.chmod(stale, 0o640)
        matcher = envfiles.GhoTokenMatcher()
        counts = envfiles.sweep(self.root, matcher, NEW_GHO)
        self.assertEqual([(c.stale, c.current) for c in counts], [(1, 0), (0, 1)])
        self.assertEqual(envfiles.rewrite(counts, matcher, NEW_GHO), 1)
        text = stale.read_text(encoding="utf-8")
        self.assertIn(NEW_GHO, text)
        self.assertNotIn(OLD_GHO, text)
        self.assertTrue(text.endswith("A=1\n"))
        self.assertEqual(stat.S_IMODE(stale.stat().st_mode), 0o640)
        self.assertEqual(sum(c.stale for c in envfiles.sweep(self.root, matcher, NEW_GHO)), 0)

    def test_key_matcher_keeps_quotes_and_export(self) -> None:
        path = self._write(
            ".env",
            "export API_OPENAI_KEY='old-one'\nINFINITO_API_OPENAI_KEY=\"old-two\"\n"
            "API_OPENAI_KEY_FILE=keep\nOTHER=old-one\nAPI_OPENAI_KEY=\n",
        )
        matcher = envfiles.KeyMatcher(("API_OPENAI_KEY", "INFINITO_API_OPENAI_KEY"))
        counts = envfiles.sweep(self.root, matcher, "fresh")
        self.assertEqual((counts[0].stale, counts[0].current), (2, 0))
        envfiles.rewrite(counts, matcher, "fresh")
        self.assertEqual(
            path.read_text(encoding="utf-8"),
            "export API_OPENAI_KEY='fresh'\nINFINITO_API_OPENAI_KEY=\"fresh\"\n"
            "API_OPENAI_KEY_FILE=keep\nOTHER=old-one\nAPI_OPENAI_KEY=\n",
        )


if __name__ == "__main__":
    unittest.main()
