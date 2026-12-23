from __future__ import annotations

import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from pkgmgr.actions.release.files import (
    update_cargo_version,
    update_changelog,
    update_flake_version,
    update_pkgbuild_version,
    update_pyproject_version,
    update_spec_changelog,
    update_spec_version,
)

FILES = {
    "pyproject.toml": '[project]\nname = "demo"\nversion = "1.2.3"\n',
    "flake.nix": '{\n  pname = "demo";\n  version = "1.2.3";\n}\n',
    "PKGBUILD": "pkgname=demo\npkgver=1.2.3\npkgrel=1\n",
    "demo.spec": "Name: demo\nVersion: 1.2.3\nRelease: 1\n",
    "Cargo.toml": '[package]\nname = "demo"\nversion = "1.2.3"\n',
    "Cargo.lock": '[[package]]\nname = "demo"\nversion = "1.2.3"\n',
}
LINE_ENDS = ("\n", "\r\n")


class TestLineEnds(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name)

    def _path(self, name: str) -> str:
        return str(self.repo / name)

    def _write(self, name: str, text: str, line_end: str) -> None:
        (self.repo / name).write_bytes(text.replace("\n", line_end).encode())

    def test_a_new_version_leaves_the_line_ends_alone(self) -> None:
        for line_end in LINE_ENDS:
            with self.subTest(line_end=line_end):
                for name, text in FILES.items():
                    self._write(name, text, line_end)

                with redirect_stdout(io.StringIO()):
                    update_pyproject_version(self._path("pyproject.toml"), "2.0.0")
                    update_flake_version(self._path("flake.nix"), "2.0.0")
                    update_pkgbuild_version(self._path("PKGBUILD"), "2.0.0")
                    update_spec_version(self._path("demo.spec"), "2.0.0")
                    update_cargo_version(str(self.repo), "2.0.0")

                for name, text in FILES.items():
                    released = text.replace("1.2.3", "2.0.0").replace("\n", line_end)
                    self.assertEqual((self.repo / name).read_bytes(), released.encode())

    def test_a_new_entry_has_the_line_ends_of_the_older_ones(self) -> None:
        old = "## [1.2.3] - 2026-01-01\n\nOld\n"
        for line_end in LINE_ENDS:
            with self.subTest(line_end=line_end):
                self._write("CHANGELOG.md", f"# Changelog\n\n{old}", line_end)
                self._write(
                    "demo.spec", f"{FILES['demo.spec']}\n%changelog\n", line_end
                )

                with redirect_stdout(io.StringIO()):
                    update_changelog(self._path("CHANGELOG.md"), "2.0.0", "New")
                    update_spec_changelog(
                        self._path("demo.spec"), "demo", "2.0.0", "New"
                    )

                for name in ("CHANGELOG.md", "demo.spec"):
                    lines = (self.repo / name).read_bytes().splitlines(keepends=True)
                    ends = {line[len(line.rstrip(b"\r\n")) :] for line in lines}
                    self.assertEqual(ends, {line_end.encode()})
                    self.assertTrue(any(b"New" in line for line in lines))


if __name__ == "__main__":
    unittest.main()
