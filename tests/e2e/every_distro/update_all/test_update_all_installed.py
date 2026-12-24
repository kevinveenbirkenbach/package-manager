import unittest

from tests.e2e._update import INSTALLED, run_update


class TestIntegrationUpdateAllInstalled(unittest.TestCase):
    def test_update_all_repositories_shallow_pkgmgr_no_system(self) -> None:
        run_update([INSTALLED], "--all")


if __name__ == "__main__":
    unittest.main()
