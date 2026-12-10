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

    def test_text_listing_ignores_digit_hashes_and_flake_revs(self):
        listing = (
            "Name:               package-manager\n"
            "Locked flake URL:   path:/src/package-manager?rev=4f2a9c0d\n"
            "Store paths:        "
            "/nix/store/0phzdqzcmzgv2lnx4lrci09l8jcp1krq-package-manager-2.6.1\n"
        )
        with (
            patch.object(installed.shutil, "which", return_value="/usr/bin/nix"),
            patch.object(installed, "_run_nix", side_effect=_nix("", listing)),
        ):
            found = installed.get_installed_nix_profile_version("package-manager")
        self.assertEqual(found.version, "2.6.1")

    def test_text_listing_matches_the_exact_package_name_only(self):
        listing = (
            "Store paths:        "
            "/nix/store/gitzdqzcmzgv2lnx4lrci09l8jcp1krq-gitui-0.26.3\n"
            "Store paths:        "
            "/nix/store/makedqzcmzgv2lnx4lrci09l8jcp1krq-cmake-3.30.1\n"
        )
        with (
            patch.object(installed.shutil, "which", return_value="/usr/bin/nix"),
            patch.object(installed, "_run_nix", side_effect=_nix("", listing)),
        ):
            self.assertIsNone(installed.get_installed_nix_profile_version("git"))
            self.assertIsNone(installed.get_installed_nix_profile_version("make"))

    def _assert_profile_version(self, store_paths: list[str], expected: str) -> None:
        profile = {"elements": {"git": {"storePaths": store_paths}}}
        listing = f"Store paths:        {' '.join(store_paths)}\n"
        for json_output, text_output in ((json.dumps(profile), ""), ("", listing)):
            with (
                self.subTest(json=bool(json_output), paths=store_paths),
                patch.object(installed.shutil, "which", return_value="/usr/bin/nix"),
                patch.object(
                    installed, "_run_nix", side_effect=_nix(json_output, text_output)
                ),
            ):
                found = installed.get_installed_nix_profile_version("git")
                self.assertEqual(
                    found, installed.InstalledVersion(name="git", version=expected)
                )

    def test_hyphenated_version_is_kept_whole_in_json_and_text(self):
        self._assert_profile_version(
            ["/nix/store/gitzdqzcmzgv2lnx4lrci09l8jcp1krq-git-2.44.0-1"], "2.44.0-1"
        )

    def test_output_suffix_is_not_part_of_the_version(self):
        self._assert_profile_version(
            [
                "/nix/store/aaaazdqzcmzgv2lnx4lrci09l8jcp1krq-git-2.44.0-man",
                "/nix/store/bbbbzdqzcmzgv2lnx4lrci09l8jcp1krq-git-2.44.0",
            ],
            "2.44.0",
        )

    def test_a_package_installed_only_as_named_outputs_reports_its_version(self):
        self._assert_profile_version(
            [
                "/nix/store/ddddzdqzcmzgv2lnx4lrci09l8jcp1krq-git-2.44.0-bin",
                "/nix/store/eeeezdqzcmzgv2lnx4lrci09l8jcp1krq-git-2.44.0-man",
            ],
            "2.44.0",
        )

    def test_unstable_snapshot_version_is_kept_whole_in_json_and_text(self):
        self._assert_profile_version(
            ["/nix/store/cccczdqzcmzgv2lnx4lrci09l8jcp1krq-git-0-unstable-2026-12-01"],
            "0-unstable-2026-12-01",
        )

    def test_store_path_with_a_trailing_newline_yields_no_version(self):
        self.assertIsNone(installed._extract_version_from_store_path(f"{STORE_PATH}\n"))


if __name__ == "__main__":
    unittest.main()
