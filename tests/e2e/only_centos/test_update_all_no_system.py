"""
Integration test: update all configured repositories WITHOUT system updates,
first by `nix run .#pkgmgr`, then with the installed command over everything
that the first one installed.
"""

import unittest

from tests.e2e._update import INSTALLED, NIX_RUN, run_update


class TestIntegrationUpdateAllshallowNoSystem(unittest.TestCase):
    def test_the_installed_command_updates_what_nix_run_installed(self) -> None:
        run_update([NIX_RUN, INSTALLED], "--all")


if __name__ == "__main__":
    unittest.main()
