import unittest

from tests.e2e._update import run_update


class TestIntegrationUpdateAllInstalled(unittest.TestCase):
    def test_update_all_repositories_shallow_pkgmgr_no_system(self) -> None:
        run_update(["pkgmgr"], "--all")


if __name__ == "__main__":
    unittest.main()
