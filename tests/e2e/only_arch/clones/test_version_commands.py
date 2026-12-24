"""
End-to-end tests for the `pkgmgr version` command.

We verify three usage patterns:

1) pkgmgr version
   - Run from inside the package-manager repository
     so that "current repository" resolution works.

2) pkgmgr version pkgmgr
   - Run from inside the package-manager repository
     with an explicit identifier.

3) pkgmgr version --all
   - Run from the project root (or wherever the tests are started),
     ensuring that the --all flag does not depend on the current
     working directory.
"""

from __future__ import annotations

import os
import runpy
import sys
import unittest

from tests.e2e._clones import cloned_pkgmgr_repo_dir
from tests.e2e._util import PROJECT_ROOT


class TestIntegrationVersionCommands(unittest.TestCase):
    """
    E2E tests for the pkgmgr 'version' command.

    Important:
    - We treat any non-zero SystemExit as a test failure and print
      helpful diagnostics (command, working directory, exit code).
    """

    @classmethod
    def setUpClass(cls) -> None:
        # Determine the package-manager repo directory from the merged config
        cls.pkgmgr_repo_dir = cloned_pkgmgr_repo_dir()

    # ------------------------------------------------------------------
    # Helper
    # ------------------------------------------------------------------

    def _run_pkgmgr_version(self, extra_args, cwd: str | None = None) -> None:
        """
        Run `pkgmgr version` with optional extra arguments and
        an optional working directory override.

        Any non-zero exit code is turned into an AssertionError
        with additional diagnostics.
        """
        if extra_args is None:
            extra_args = []

        cmd_repr = "pkgmgr version " + " ".join(extra_args)
        original_argv = list(sys.argv)
        original_cwd = os.getcwd()

        try:
            if cwd is not None:
                os.chdir(cwd)

            sys.argv = ["pkgmgr", "version"] + extra_args

            try:
                runpy.run_module("pkgmgr", run_name="__main__")
            except SystemExit as exc:
                code = exc.code if isinstance(exc.code, int) else str(exc.code)
                if code != 0:
                    print("[TEST] SystemExit caught while running pkgmgr version")
                    print(f"[TEST] Command : {cmd_repr}")
                    print(f"[TEST] Working directory: {os.getcwd()}")
                    print(f"[TEST] Exit code: {code}")
                    raise AssertionError(
                        f"{cmd_repr!r} failed with exit code {code}. "
                        "Scroll up to inspect the output printed before failure."
                    ) from exc
                # exit code 0 is considered success

        finally:
            # Restore environment
            os.chdir(original_cwd)
            sys.argv = original_argv

    # ------------------------------------------------------------------
    # Tests
    # ------------------------------------------------------------------

    def test_version_current_repo(self) -> None:
        """
        Run: pkgmgr version

        We run this from inside the package-manager repository so that
        "current repository" resolution works and no identifier lookup
        for 'src' (or similar) is performed.
        """
        self._run_pkgmgr_version(extra_args=[], cwd=self.pkgmgr_repo_dir)

    def test_version_specific_identifier(self) -> None:
        """
        Run: pkgmgr version pkgmgr

        Also executed from inside the package-manager repository, but
        with an explicit identifier.
        """
        self._run_pkgmgr_version(extra_args=["pkgmgr"], cwd=self.pkgmgr_repo_dir)

    def test_version_all_repositories(self) -> None:
        """
        Run: pkgmgr version --all

        This does not depend on the current working directory, but we
        run it from PROJECT_ROOT for clarity and to mirror typical usage
        in CI.
        """
        self._run_pkgmgr_version(extra_args=["--all"], cwd=PROJECT_ROOT)


if __name__ == "__main__":
    unittest.main()
