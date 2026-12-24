"""
Integration test: update ONLY the 'pkgmgr' repository with system updates enabled.

This test is intended to be run inside the Docker container where:
  - network access is available,
  - the config/config.yaml is present,
  - and it is safe to perform real git operations.

It passes if BOTH commands complete successfully (in separate tests):
  1) pkgmgr update pkgmgr --clone-mode shallow --no-verification --system
  2) nix run .#pkgmgr -- update pkgmgr --clone-mode shallow --no-verification --system
"""

import unittest

from tests.e2e._update import run_update


class TestIntegrationUpdatePkgmgrWithSystem(unittest.TestCase):
    def test_update_pkgmgr_shallow_pkgmgr_with_system(self) -> None:
        run_update(["pkgmgr"], "pkgmgr", "--system")

    def test_update_pkgmgr_shallow_nix_pkgmgr_with_system(self) -> None:
        run_update(["nix", "run", ".#pkgmgr", "--"], "pkgmgr", "--system")


if __name__ == "__main__":
    unittest.main()
