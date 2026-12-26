from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pkgmgr.core.version.installed import get_installed_python_version


class InstalledPythonVersionTests(unittest.TestCase):
    def setUp(self) -> None:
        site = tempfile.TemporaryDirectory()
        self.addCleanup(site.cleanup)
        for name, version in (("build", "1.6.1"), ("My_Tool", "3.0.0")):
            info = Path(site.name, f"{name}-{version}.dist-info")
            info.mkdir()
            (info / "METADATA").write_text(
                f"Metadata-Version: 2.1\nName: {name}\nVersion: {version}\n",
                encoding="utf-8",
            )
        library = [entry for entry in sys.path if not entry.endswith("-packages")]
        environment = patch.object(sys, "path", [site.name, *library])
        environment.start()
        self.addCleanup(environment.stop)

    def _version(self, *candidates: str) -> str | None:
        found = get_installed_python_version(*candidates)
        return found.version if found else None

    def test_a_package_whose_name_is_part_of_the_repository_name_does_not_count(
        self,
    ) -> None:
        self.assertIsNone(self._version("image-builder"))
        self.assertIsNone(self._version("bui"))

    def test_spelling_variants_of_the_name_still_match(self) -> None:
        for name in ("my-tool", "my_tool", "my.tool", "My_Tool"):
            with self.subTest(name=name):
                self.assertEqual(self._version("unknown", name), "3.0.0")


if __name__ == "__main__":
    unittest.main()
