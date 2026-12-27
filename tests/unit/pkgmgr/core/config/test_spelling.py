from __future__ import annotations

import unittest

from pkgmgr.core.config.load import _merge_repo_lists


class SpellingTests(unittest.TestCase):
    def test_another_spelling_keeps_the_pins(self):
        pins = {"gpg_keys": ["K"]}
        base = [{"provider": "p", "account": "a", "repository": "r", "verified": pins}]

        _merge_repo_lists(base, [{"provider": "P", "account": "A", "repository": "R"}])

        self.assertEqual([entry["verified"] for entry in base], [pins])

    def test_two_spellings_of_one_file_stay_two_and_keep_the_pins(self):
        pins = {"gpg_keys": ["K"]}
        default = {"provider": "p", "account": "a", "repository": "r"}
        for first, second in (("r", "R"), ("R", "r"), ("Rr", "rR")):
            with self.subTest(first=first, second=second):
                base = [{**default, "repository": first.lower(), "verified": pins}]
                new = [{**default, "repository": name} for name in (first, second)]

                _merge_repo_lists(base, new)

                named = {entry["repository"]: entry.get("verified") for entry in base}
                self.assertEqual(named, dict.fromkeys(named, pins))
                self.assertLessEqual({first, second}, set(named))


if __name__ == "__main__":
    unittest.main()
