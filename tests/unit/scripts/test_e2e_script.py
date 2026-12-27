from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from tests.support.programs import fake_programs

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "scripts" / "test" / "test-e2e.sh"
DOCKER = Path(__file__).with_name("fake_programs") / "broken_e2e_docker"
PASSING = ("every_distro/good/test_good.py", "only_debian/test_good.py")
BROKEN = "every_distro/broken/test_broken.py"


class EndToEndScriptTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tools = os.environ["PATH"]

    def _checkout(self, *tests: str) -> Path:
        """
        Args:
            tests: test files below tests/e2e, each in folders that become
                packages.

        Returns:
            A checkout that holds them and the installer of debian.
        """
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        root = Path(scratch.name)
        (root / "scripts" / "installation" / "debian").mkdir(parents=True)
        e2e = root / "tests" / "e2e"
        e2e.mkdir(parents=True)
        for test in tests:
            path = e2e / test
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
            for folder in path.relative_to(e2e).parents:
                (e2e / folder / "__init__.py").touch()
        return root

    def _run(self, checkout: Path, pattern: str) -> tuple[int, str, list[str]]:
        """
        Args:
            checkout: the checkout whose end-to-end tests run.
            pattern: the names of the test files.

        Returns:
            The exit code, the messages and the suites that got a container.
        """
        calls = fake_programs(self, {"docker": f'. "{DOCKER}"'})
        done = subprocess.run(
            ["/bin/bash", str(SCRIPT)],
            cwd=checkout,
            env={
                **os.environ,
                "PATH": f"{os.environ['PATH']}{os.pathsep}{self.tools}",
                "PKGMGR_DISTRO": "debian",
                "TEST_PATTERN": pattern,
                "NIX_CONFIG": "",
                "E2E_FOLDER": "",
            },
            check=False,
            capture_output=True,
            text=True,
        )
        suites = [
            call[-1] for call in calls() if "scripts/test/container/e2e.sh" in call
        ]
        return done.returncode, done.stderr, sorted(suites)

    def test_a_failing_suite_is_named_and_fails_the_run(self) -> None:
        code, said, suites = self._run(self._checkout(*PASSING, BROKEN), "test_*.py")
        self.assertEqual(code, 1, said)
        self.assertEqual(len(suites), 3)
        self.assertIn("[e2e] every_distro/broken failed on debian\n", said)
        self.assertNotIn("every_distro/good", said)

    def test_a_pattern_without_a_match_fails_the_run(self) -> None:
        code, said, suites = self._run(self._checkout(*PASSING), "test_clone_*.py")
        self.assertEqual((code, suites), (1, []), said)
        self.assertIn("matches 'test_clone_*.py'\n", said)

    def test_a_test_outside_of_the_folders_fails_the_run(self) -> None:
        for outside, named in (
            ("test_new.py", "./test_new.py"),
            ("new/test_new.py", "./new/test_new.py"),
        ):
            with self.subTest(outside=outside):
                code, said, suites = self._run(
                    self._checkout(*PASSING, outside), "test_*.py"
                )
                self.assertEqual((code, suites), (1, []), said)
                self.assertIn(f"{named}\n", said)

    def test_a_folder_without_an_init_fails_the_run(self) -> None:
        checkout = self._checkout(*PASSING, "every_distro/good/new/test_new.py")
        (checkout / "tests/e2e/every_distro/good/new/__init__.py").unlink()
        code, said, suites = self._run(checkout, "test_*.py")
        self.assertEqual((code, suites), (1, []), said)
        self.assertIn("every_distro/good/new\n", said)


if __name__ == "__main__":
    unittest.main()
