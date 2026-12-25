import unittest
from unittest.mock import patch

from pkgmgr.actions.publish.git_tags import head_semver_tags
from tests.support.git_sandbox import AUTHOR, git, isolated_root, origin_and_repo


class TestHeadSemverTags(unittest.TestCase):
    @patch("pkgmgr.actions.publish.git_tags.get_tags_at_ref", return_value=[])
    def test_no_tags(self, _mock_get_tags_at_ref) -> None:
        self.assertEqual(head_semver_tags(), [])

    @patch(
        "pkgmgr.actions.publish.git_tags.get_tags_at_ref",
        return_value=["v2.0.0", "nope", "v1.0.0", "v1.2.0"],
    )
    def test_filters_and_sorts_semver(self, _mock_get_tags_at_ref) -> None:
        self.assertEqual(head_semver_tags(), ["v1.0.0", "v1.2.0", "v2.0.0"])

    def test_a_name_with_one_more_character_is_another_tag(self) -> None:
        _, repo = origin_and_repo(isolated_root(self, AUTHOR))
        for name in ("v0.0.1", "v0.0.2\u2003", "v0.0.3\u2028x", "v0.0.4\x85"):
            git(repo, "tag", name)

        self.assertEqual(head_semver_tags(repo), ["v0.0.1"])
