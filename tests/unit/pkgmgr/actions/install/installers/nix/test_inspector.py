from __future__ import annotations

import json
import unittest

from pkgmgr.actions.install.installers.nix.profile import NixProfileInspector

from ._fakes import FakeNix, FakeRunner, FakeRunResult, element, installer_on, repo_ctx


class TestNixProfileInspector(unittest.TestCase):
    def test_list_json_accepts_raw_string(self) -> None:
        payload = {
            "elements": {"pkgmgr-1": {"attrPath": "packages.x86_64-linux.pkgmgr"}}
        }
        raw = json.dumps(payload)
        runner = FakeRunner(default=raw)
        insp = NixProfileInspector()
        data = insp.list_json(ctx=None, runner=runner)
        self.assertEqual(
            data["elements"]["pkgmgr-1"]["attrPath"], "packages.x86_64-linux.pkgmgr"
        )

    def test_list_json_accepts_result_object(self) -> None:
        payload = {
            "elements": {"pkgmgr-1": {"attrPath": "packages.x86_64-linux.pkgmgr"}}
        }
        raw = json.dumps(payload)
        runner = FakeRunner(default=FakeRunResult(0, stdout=raw))
        insp = NixProfileInspector()
        data = insp.list_json(ctx=None, runner=runner)
        self.assertEqual(
            data["elements"]["pkgmgr-1"]["attrPath"], "packages.x86_64-linux.pkgmgr"
        )

    def test_find_remove_tokens_for_output_includes_output_first(self) -> None:
        payload = {
            "elements": {
                "pkgmgr-1": {
                    "name": "pkgmgr-1",
                    "attrPath": "packages.x86_64-linux.pkgmgr",
                },
                "default-1": {
                    "name": "default-1",
                    "attrPath": "packages.x86_64-linux.default",
                },
            }
        }
        raw = json.dumps(payload)
        runner = FakeRunner(default=FakeRunResult(0, stdout=raw))
        insp = NixProfileInspector()
        tokens = insp.find_remove_tokens_for_output(
            ctx=None, runner=runner, output="pkgmgr"
        )
        self.assertEqual(tokens[0], "pkgmgr")
        self.assertIn("pkgmgr-1", tokens)

    def test_find_remove_tokens_for_store_prefixes(self) -> None:
        payload = {
            "elements": {
                "pkgmgr-1": {
                    "name": "pkgmgr-1",
                    "attrPath": "packages.x86_64-linux.pkgmgr",
                    "storePaths": [
                        "/nix/store/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa-pkgmgr"
                    ],
                },
                "something": {
                    "name": "other",
                    "attrPath": "packages.x86_64-linux.other",
                    "storePaths": ["/nix/store/bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb-other"],
                },
            }
        }
        raw = json.dumps(payload)
        runner = FakeRunner(default=FakeRunResult(0, stdout=raw))
        insp = NixProfileInspector()
        tokens = insp.find_remove_tokens_for_store_prefixes(
            ctx=None,
            runner=runner,
            prefixes=["/nix/store/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa-pkgmgr"],
        )
        self.assertIn("pkgmgr-1", tokens)


def _profile(urls: dict[str, str]) -> FakeNix:
    entries = {
        name: element(url, "/nix/store/any", "default") for name, url in urls.items()
    }
    return FakeNix(entries, builds={})


class TestEntriesOfOtherFlakes(unittest.TestCase):
    def test_a_failed_install_keeps_the_packages_of_other_flakes(self) -> None:
        nix = _profile(
            {
                "alpha": "git+file:///repos/alpha",
                "beta": "path:/repos/beta",
                "tool": "github:owner/tool",
            }
        )

        with self.assertRaises(SystemExit):
            installer_on(nix).run(repo_ctx("/repos/broken"))

        self.assertEqual(sorted(nix.elements), ["alpha", "beta", "tool"])

    def test_an_update_keeps_the_packages_of_other_flakes(self) -> None:
        nix = _profile(
            {
                "alpha": "git+file:///repos/alpha",
                "broken-1": "git+file:///repos/broken-1",
            }
        )
        installer = installer_on(nix)
        installer._indices_supported = False

        with self.assertRaises(SystemExit):
            installer.run(repo_ctx("/repos/broken", force_update=True))

        self.assertEqual(sorted(nix.elements), ["alpha", "broken-1"])

    def test_the_own_entry_is_still_replaced(self) -> None:
        nix = _profile(
            {"alpha": "git+file:///repos/alpha", "broken": "git+file:///repos/broken"}
        )

        tokens = NixProfileInspector().find_remove_tokens_for_output(
            repo_ctx("/repos/broken"), nix, "default"
        )

        self.assertIn("broken", tokens)
        self.assertNotIn("alpha", tokens)
