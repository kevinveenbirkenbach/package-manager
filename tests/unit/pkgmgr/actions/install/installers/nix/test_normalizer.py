from __future__ import annotations

import unittest

from pkgmgr.actions.install.installers.nix.profile.normalizer import normalize_elements


class TestNormalizer(unittest.TestCase):
    def test_normalize_elements_handles_missing_elements(self) -> None:
        self.assertEqual(normalize_elements({}), [])

    def test_normalize_elements_collects_store_paths(self) -> None:
        data = {
            "elements": {
                "pkgmgr-1": {
                    "name": "pkgmgr-1",
                    "attrPath": "packages.x86_64-linux.pkgmgr",
                    "storePaths": [
                        "/nix/store/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa-pkgmgr"
                    ],
                },
                "2": {
                    "name": "foo",
                    "attrPath": "packages.x86_64-linux.default",
                    "storePath": "/nix/store/bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb-foo",
                },
            }
        }
        entries = normalize_elements(data)
        self.assertEqual(len(entries), 2)
        self.assertTrue(entries[0].store_paths)
