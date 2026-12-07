import json
import unittest
from unittest.mock import patch

from pkgmgr.core.version import installed

STORE_PATH = "/nix/store/hphzdqzcmzgv2lnx4lrci09l8jcp1krq-package-manager-1.7.2"
PROFILE = {
    "elements": {
        "package-manager": {"active": True, "storePaths": [STORE_PATH]},
    },
    "version": 3,
}
TEXT_PROFILE = (
    "Name:               \x1b[1mpackage-manager\x1b[0m\n"
    f"Store paths:        \x1b[1m{STORE_PATH}\x1b[0m\n"
)


def _nix(json_output: str, text_output: str):
    def run(args: list[str]) -> tuple[int, str, str]:
        return (0, json_output, "") if "--json" in args else (0, text_output, "")

    return run


class TestNixProfileVersion(unittest.TestCase):
    def test_element_named_by_its_key_reports_its_store_path_version(self):
        with (
            patch.object(installed.shutil, "which", return_value="/usr/bin/nix"),
            patch.object(
                installed, "_run_nix", side_effect=_nix(json.dumps(PROFILE), "")
            ),
        ):
            found = installed.get_installed_nix_profile_version("package-manager")
        self.assertEqual(
            found, installed.InstalledVersion(name="package-manager", version="1.7.2")
        )

    def test_coloured_text_listing_yields_the_version_not_an_escape_code(self):
        with (
            patch.object(installed.shutil, "which", return_value="/usr/bin/nix"),
            patch.object(installed, "_run_nix", side_effect=_nix("", TEXT_PROFILE)),
        ):
            found = installed.get_installed_nix_profile_version("package-manager")
        self.assertEqual(found.version, "1.7.2")


if __name__ == "__main__":
    unittest.main()
