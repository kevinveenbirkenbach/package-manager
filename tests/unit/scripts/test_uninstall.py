from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

UNINSTALL = Path(__file__).resolve().parents[3] / "scripts" / "uninstall.sh"
KEPT = "alias ll='ls -l'\n"
ACTIVATION = (
    'if [ -d "$HOME/.venvs/pkgmgr" ]; then\n  . "$HOME/.venvs/pkgmgr/bin/activate"\n'
)

ONE_LINE = (
    'if [ -d "${HOME}/.venvs/pkgmgr" ]; then '
    '. "${HOME}/.venvs/pkgmgr/bin/activate"; if [ -n "${PS1:-}" ]; then '
    'echo "Global Python virtual environment '
    "'~/.venvs/pkgmgr' activated.\"; fi; fi\n"
)
OWN = (
    'export PATH="$HOME/.venvs/pkgmgr-tools/bin:$PATH"\n'
    '. "$HOME/.venvs/pkgmgr-tools/bin/activate"\n'
    "alias old='ls ~/.venvs/pkgmgr'\n"
)


class UninstallTests(unittest.TestCase):
    def setUp(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.home = Path(scratch.name)

    def _uninstall(self) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["bash", str(UNINSTALL)],
            env={**os.environ, "HOME": str(self.home)},
            capture_output=True,
            text=True,
            check=False,
        )

    def test_the_lines_of_pkgmgr_leave_the_shell_files(self) -> None:
        for name in (".bashrc", ".zshrc"):
            (self.home / name).write_text(ACTIVATION + KEPT, encoding="utf-8")
        (self.home / ".venvs" / "pkgmgr").mkdir(parents=True)

        result = self._uninstall()

        self.assertEqual(result.returncode, 0, result.stderr)
        for name in (".bashrc", ".zshrc"):
            self.assertEqual((self.home / name).read_text(encoding="utf-8"), KEPT)
        self.assertFalse((self.home / ".venvs" / "pkgmgr").exists())

    def test_lines_that_pkgmgr_did_not_write_stay(self) -> None:
        shell = self.home / ".bashrc"
        shell.write_text(KEPT + ONE_LINE + OWN, encoding="utf-8")

        self._uninstall()

        self.assertEqual(shell.read_text(encoding="utf-8"), KEPT + OWN)

    def test_a_shell_file_that_is_a_link_stays_one(self) -> None:
        target = self.home / "dotfiles"
        target.write_text(ACTIVATION + KEPT, encoding="utf-8")
        (self.home / ".bashrc").symlink_to(target)

        self._uninstall()

        self.assertTrue((self.home / ".bashrc").is_symlink())
        self.assertEqual(target.read_text(encoding="utf-8"), KEPT)


if __name__ == "__main__":
    unittest.main()
