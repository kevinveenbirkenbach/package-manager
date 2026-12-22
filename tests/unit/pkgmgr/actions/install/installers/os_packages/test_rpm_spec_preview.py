from __future__ import annotations

import io
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from pkgmgr.actions.install.installers.os_packages.rpm_spec import RpmSpecInstaller

SPEC = "Name: demo\nVersion: 1.0\n"


class TestRpmSpecPreview(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name, "home")
        self.repo = Path(tmp.name, "repo")
        self.repo.mkdir()
        (self.repo / "demo.spec").write_text(SPEC)
        self.earlier_build = self.home / "rpmbuild" / "BUILD" / "demo-1.0"
        self.earlier_build.mkdir(parents=True)
        (self.earlier_build / "kept.txt").write_text("earlier build\n")
        home = patch.dict(os.environ, {"HOME": str(self.home)})
        home.start()
        self.addCleanup(home.stop)

    def _run(self, preview: bool) -> None:
        ctx = SimpleNamespace(repo_dir=str(self.repo), preview=preview)
        with (
            patch("pkgmgr.actions.install.installers.os_packages.rpm_spec.run_command"),
            redirect_stdout(io.StringIO()),
        ):
            RpmSpecInstaller().run(ctx)

    def _files(self) -> list[str]:
        return sorted(
            str(path.relative_to(self.home))
            for path in self.home.rglob("*")
            if path.is_file()
        )

    def test_a_preview_changes_no_file(self) -> None:
        before = self._files()

        self._run(preview=True)

        self.assertEqual(self._files(), before)

    def test_an_install_prepares_the_source_tarball(self) -> None:
        self._run(preview=False)

        self.assertIn("rpmbuild/SOURCES/demo-1.0.tar.gz", self._files())


if __name__ == "__main__":
    unittest.main()
