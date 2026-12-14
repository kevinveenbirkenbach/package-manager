import unittest
from types import SimpleNamespace
from unittest.mock import patch

from pkgmgr.actions.branch.sweep import classify

SHA = "a" * 40


def _repo(merged_heads: dict[str, int]) -> SimpleNamespace:
    return SimpleNamespace(
        first_parent=set(),
        default="origin/main",
        repo="/repo",
        forge=SimpleNamespace(merged_heads=merged_heads),
    )


class TestMergedByOrder(unittest.TestCase):
    def _merged_by(self, *, line, patch_merged, merged_heads):
        with (
            patch.object(classify, "_is_ancestor", return_value=False),
            patch.object(classify, "_in_line", return_value=line),
            patch.object(classify, "_patch_merged", return_value=patch_merged),
        ):
            return classify._merged_by(_repo(merged_heads), SHA)

    def test_line_wins_over_forge(self):
        self.assertEqual(
            self._merged_by(line="release", patch_merged=False, merged_heads={SHA: 7}),
            "line:release",
        )

    def test_patch_wins_over_forge(self):
        self.assertEqual(
            self._merged_by(line=None, patch_merged=True, merged_heads={SHA: 7}),
            "patch",
        )

    def test_forge_only_when_git_has_no_evidence(self):
        self.assertEqual(
            self._merged_by(line=None, patch_merged=False, merged_heads={SHA: 7}),
            "pr#7",
        )

    def test_unmerged_without_any_evidence(self):
        self.assertIsNone(
            self._merged_by(line=None, patch_merged=False, merged_heads={})
        )


if __name__ == "__main__":
    unittest.main()
