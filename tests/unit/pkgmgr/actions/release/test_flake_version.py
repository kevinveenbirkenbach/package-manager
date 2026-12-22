from __future__ import annotations

import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from pkgmgr.actions.release.files import update_flake_version

FLAKE = """{
  outputs = { self, nixpkgs }: {
    packages.default = buildPythonApplication {
      pname = "tool";
      version = "1.2.3";
      propagatedBuildInputs = [
        (buildPythonPackage {
          pname = "dependency";
          version = "0.5.0";
        })
      ];
    };
    packages.tool = buildPythonApplication {
      pname = "tool";
      version = "1.2.3";
    };
  };
}
"""


class TestFlakeVersion(unittest.TestCase):
    def test_a_pinned_dependency_keeps_its_version(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "flake.nix")
            path.write_text(FLAKE)

            with redirect_stdout(io.StringIO()):
                update_flake_version(str(path), "1.2.4")

            self.assertEqual(
                path.read_text(),
                FLAKE.replace('version = "1.2.3"', 'version = "1.2.4"'),
            )


if __name__ == "__main__":
    unittest.main()
