from __future__ import annotations

import unittest

from pkgmgr.core.config.load import _merge_repo_lists


class SpellingTests(unittest.TestCase):
    def test_another_spelling_keeps_the_pins(self):
        pins = {"gpg_keys": ["K"]}
        base = [{"provider": "p", "account": "a", "repository": "r", "verified": pins}]

        _merge_repo_lists(base, [{"provider": "P", "account": "A", "repository": "R"}])

        self.assertEqual([entry["verified"] for entry in base], [pins])


if __name__ == "__main__":
    unittest.main()
