"""
Integration test: clone all configured repositories using
--clone-mode https and --no-verification.

This test is intended to be run inside the Docker container where:
  - network access is available,
  - the config/config.yaml is present,
  - and it is safe to perform real git operations.

It passes if the command completes without raising an exception.
"""

import unittest

from tests.e2e._clones import clone_all_once
from tests.e2e._nix_profile import (
    nix_profile_list_debug,
    pkgmgr_help_debug,
    remove_pkgmgr_from_nix_profile,
)


class TestIntegrationCloneAllHttps(unittest.TestCase):
    def test_clone_all_repositories_https(self) -> None:
        nix_profile_list_debug("BEFORE CLEANUP")
        remove_pkgmgr_from_nix_profile()
        nix_profile_list_debug("AFTER CLEANUP")

        clone_all_once()

        pkgmgr_help_debug()


if __name__ == "__main__":
    unittest.main()
