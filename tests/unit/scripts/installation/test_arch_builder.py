from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from tests.support.programs import fake_programs, needs_normal_user

SCRIPT = (
    Path(__file__).resolve().parents[4]
    / "scripts"
    / "installation"
    / "arch"
    / "aur-builder-setup.sh"
)
RUN_AS = """
while [ "$1" != -- ]; do shift; done
shift
exec "$@"
"""


@needs_normal_user
class ArchBuilderTests(unittest.TestCase):
    def test_only_packages_of_the_distribution_are_installed(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        bash = shutil.which("bash")
        clone = '/bin/mkdir -p "$3"'
        calls = fake_programs(
            self,
            {
                "pacman": "",
                "sudo": "",
                "getent": "exit 2",
                "id": "exit 1",
                "rm": "",
                "sleep": "",
                "git": clone,
                "makepkg": "",
                "runuser": RUN_AS,
            },
        )
        Path(os.environ["PATH"], "bash").symlink_to(bash)

        result = subprocess.run(
            [bash, str(SCRIPT)],
            env={**os.environ, "HOME": scratch.name},
            capture_output=True,
            text=True,
            check=False,
        )

        done = calls()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("git", [call[0] for call in done if call])
        self.assertNotIn("makepkg", [call[0] for call in done if call])
        self.assertTrue([call for call in done if call[:2] == ["sudo", "useradd"]])


if __name__ == "__main__":
    unittest.main()
