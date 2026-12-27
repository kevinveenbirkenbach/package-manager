from __future__ import annotations

import os
import unittest
from pathlib import Path

from tests.support.cli import context_of, run_cli
from tests.support.git_sandbox import isolated_root

ADDRESS = "https://github.com/alice/mytool"


class ConfigItemTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = isolated_root(self, {})

    def _add(self, *argv: str) -> tuple[int, str, str]:
        ctx = context_of([], self.root, self.root)
        ctx.config_merged["directories"] = {"repositories": f"{self.root}/base"}
        return run_cli(["config", "add", *argv], ctx)

    def test_what_exists_here_is_a_folder_and_an_address_never_is(self) -> None:
        for item, code in ((ADDRESS, 0), ("github.com/alice/mytool", 1)):
            with self.subTest(item=item):
                self.assertEqual(self._add(item, "--preview")[0], 0)
                os.makedirs(item)
                self.assertEqual(self._add(item, "--preview")[0], code)

    def test_a_text_of_no_kind_is_refused(self) -> None:
        for item in ("", "mytool", "./gone", "/srv/gone/folder/here", "a/b/c/d"):
            with self.subTest(item=item):
                code, _, err = self._add(item)

                self.assertEqual(code, 2)
                self.assertIn("no such folder", err)

    def test_flags_and_addresses_do_not_mix_and_a_preview_needs_one(self) -> None:
        flags = ("--provider", "github.com", "--account", "a", "--repository", "b")
        for argv in ((ADDRESS, "--ignore"), (*flags, "--preview"), ("--preview",)):
            with self.subTest(argv=argv):
                self.assertEqual(self._add(*argv)[0], 2)
        self.assertFalse(Path(self.root, "config.yaml").exists())


if __name__ == "__main__":
    unittest.main()
