"""
Integration test: update all configured repositories WITHOUT system updates,
first by `nix run .#pkgmgr`, then with the installed command over everything
that the first one installed.
"""

import unittest

from tests.e2e._update import run_update


class TestIntegrationUpdateAllshallowNoSystem(unittest.TestCase):
    def test_update_all_repositories_shallow_nix_pkgmgr_no_system(self) -> None:
        run_update(["nix", "run", ".#pkgmgr", "--"], "--all")

    def test_update_all_repositories_shallow_pkgmgr_no_system(self) -> None:
        run_update(["pkgmgr"], "--all")


if __name__ == "__main__":
    unittest.main()
