from __future__ import annotations

import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from pkgmgr.actions.release.files import update_flake_version
from pkgmgr.core.version.flake import read_flake_version

OWN = 'app = build { pname = "tool"; version = "1.2.3"; };\n'
PINNED = 'dependency = build {\n  pname = "dependency";\n  version = "0.5.0";\n};\n'
REVERSED = 'dependency = build { version = "0.5.0"; pname = "dependency"; };\n'
DISTANT = """dependency = build {
  pname = "dependency";
  /* kept } */
  src = fetch { name = "tool"; };
  postPatch = ''echo "}" ${pkgs.hello} ''${x} ''' { version = "0.5.0"; '';
  version = "0.5.0";
};
"""
INTERPOLATED = 'app = build { name = "tool-${version}"; version = "1.2.3"; };\n'
VARIABLE = """let pname = "tool"; in {
  app = build { name = "${pname}-${version}"; version = "1.2.3"; };
}
"""
COMMENTED = '# version = "0.5.0"; {\nversion = "1.2.3";\n'
NAMELESS = 'version = "1.2.3";\n'


class TestFlakeVersion(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name)
        self.flake = self.repo / "flake.nix"
        self._write("pyproject.toml", '[project]\nname = "Tool"\n')

    def _write(self, name: str, text: str) -> None:
        (self.repo / name).write_text(text, encoding="utf-8")

    def _released(self, flake: str) -> str:
        """
        Returns:
            What a release of version 2.0.0 makes of a flake.nix.
        """
        self._write("flake.nix", flake)
        with redirect_stdout(io.StringIO()):
            update_flake_version(str(self.flake), "2.0.0")
        return self.flake.read_text(encoding="utf-8")

    def test_only_the_own_package_gets_the_version(self) -> None:
        for flake in (
            OWN + PINNED,
            PINNED + OWN,
            REVERSED + OWN,
            PINNED + NAMELESS,
            DISTANT + OWN,
            PINNED + INTERPOLATED,
            PINNED + VARIABLE,
            DISTANT + COMMENTED,
        ):
            with self.subTest(flake=flake):
                released = self._released(flake)

                self.assertEqual(released, flake.replace("1.2.3", "2.0.0"))
                self.assertEqual(read_flake_version(str(self.repo)), "2.0.0")

    def test_a_flake_with_dependencies_only_stays_as_it_is(self) -> None:
        self.assertEqual(self._released(PINNED), PINNED)
        self.assertIsNone(read_flake_version(str(self.repo)))

    def test_the_name_of_the_distribution_package_counts_too(self) -> None:
        self._write("PKGBUILD", "pkgname=tool-cli\n")
        flake = OWN.replace('"tool"', '"tool_cli"') + PINNED

        self.assertEqual(self._released(flake), flake.replace("1.2.3", "2.0.0"))

    def test_without_a_project_name_every_version_counts(self) -> None:
        (self.repo / "pyproject.toml").unlink()

        self.assertEqual(
            self._released(OWN + PINNED),
            (OWN + PINNED).replace("1.2.3", "2.0.0").replace("0.5.0", "2.0.0"),
        )


if __name__ == "__main__":
    unittest.main()
