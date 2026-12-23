from __future__ import annotations

import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from pkgmgr.actions.release.files import update_pyproject_version

LAYOUTS = {
    "version ends the file": '[project]\nname = "demo"\nversion = "1.2.3"\n',
    "a section follows": '[project]\nversion = "1.2.3"\n\n[tool.demo]\nkey = 1\n',
    "a blank line follows": '[project]\nversion = "1.2.3"\n\nname = "demo"\n',
}


class TestPyprojectLayout(unittest.TestCase):
    def test_a_bump_changes_nothing_but_the_version(self) -> None:
        for layout, original in LAYOUTS.items():
            with self.subTest(layout=layout), tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp, "pyproject.toml")
                path.write_text(original)

                with redirect_stdout(io.StringIO()):
                    update_pyproject_version(str(path), "1.2.4")

                self.assertEqual(path.read_text(), original.replace("1.2.3", "1.2.4"))

    def test_a_file_that_is_no_toml_is_named_and_stays(self) -> None:
        for broken in (b'[project\nversion = "1.2.3"\n', b'name = "\xff"\n'):
            with (
                self.subTest(broken=repr(broken)),
                tempfile.TemporaryDirectory() as tmp,
            ):
                path = Path(tmp, "pyproject.toml")
                path.write_bytes(broken)

                with self.assertRaisesRegex(RuntimeError, "pyproject.toml"):
                    update_pyproject_version(str(path), "1.2.4")

                self.assertEqual(path.read_bytes(), broken)


if __name__ == "__main__":
    unittest.main()
