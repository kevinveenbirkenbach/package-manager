from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import ExitStack, redirect_stdout
from pathlib import Path
from unittest import mock

from pkgmgr import cli
from pkgmgr.core.credentials.rotation import StateStore

CONFIG = {"directories": {}, "repositories": []}


class TestCredentialsRotateList(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.state_home = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _run(self, *argv: str) -> str:
        out = io.StringIO()
        with ExitStack() as stack:
            stack.enter_context(
                mock.patch("pkgmgr.cli.load_config", return_value=CONFIG)
            )
            stack.enter_context(
                mock.patch.dict(os.environ, {"XDG_STATE_HOME": str(self.state_home)})
            )
            stack.enter_context(mock.patch.object(sys, "argv", ["pkgmgr", *argv]))
            stack.enter_context(redirect_stdout(out))
            cli.main()
        return out.getvalue()

    def test_list_shows_every_credential_with_its_state(self) -> None:
        StateStore(self.state_home / "pkgmgr" / "credentials.json").put(
            "llm:openai",
            {"pending": False, "last_rotated": "2026-12-01T08:00:00+00:00"},
        )
        lines = self._run("credentials", "rotate", "list").splitlines()
        self.assertTrue(lines[0].startswith("CREDENTIAL"))
        names = [line.split()[0] for line in lines[1:]]
        self.assertIn("gh-cli", names)
        self.assertIn("llm:openai", names)
        self.assertIn(
            "2026-12-01T08:00:00+00:00",
            next(line for line in lines if line.startswith("llm:openai")),
        )

    def test_list_json_is_parseable(self) -> None:
        rows = json.loads(self._run("credentials", "rotate", "list", "--json"))
        self.assertEqual(rows[0]["name"], "gh-cli")
        self.assertEqual({row["pending"] for row in rows}, {False})


if __name__ == "__main__":
    unittest.main()
