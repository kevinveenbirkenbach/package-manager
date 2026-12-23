import io
import unittest
from contextlib import redirect_stderr

from pkgmgr.core.repository.resolve import resolve_repos


class TestResolveRepos(unittest.TestCase):
    def setUp(self) -> None:
        self.repos = [
            {
                "provider": "github.com",
                "account": "alice",
                "repository": "demo",
                "alias": "d",
            },
            {
                "provider": "github.com",
                "account": "bob",
                "repository": "common",
                "alias": "c1",
            },
            {
                "provider": "gitlab.com",
                "account": "carol",
                "repository": "common",
                "alias": "c2",
            },
        ]

    def _refused(self, identifiers, repos) -> str:
        err = io.StringIO()
        with redirect_stderr(err), self.assertRaises(SystemExit) as raised:
            resolve_repos(identifiers, repos)
        self.assertEqual(raised.exception.code, 2)
        return err.getvalue()

    def test_matches_full_identifier(self):
        result = resolve_repos(["github.com/alice/demo"], self.repos)
        self.assertEqual(result, [self.repos[0]])

    def test_matches_alias(self):
        result = resolve_repos(["d"], self.repos)
        self.assertEqual(result, [self.repos[0]])

    def test_matches_unique_repository_name(self):
        result = resolve_repos(["demo"], self.repos)
        self.assertEqual(result, [self.repos[0]])

    def test_multiple_identifiers_accumulate_matches_in_order(self):
        result = resolve_repos(["d", "github.com/bob/common"], self.repos)
        self.assertEqual(result, [self.repos[0], self.repos[1]])

    def test_every_unknown_identifier_is_named_before_the_exit(self):
        err = self._refused(["typo", "demo", "github.com/alice/other"], self.repos)

        self.assertIn("'typo'", err)
        self.assertIn("'github.com/alice/other'", err)
        self.assertNotIn("'demo'", err)
        self.assertIn("pkgmgr list --all", err)

    def test_nothing_matches_in_an_empty_config(self):
        self.assertIn("'demo'", self._refused(["demo"], []))

    def test_an_empty_identifier_does_not_match_an_empty_alias(self):
        self._refused([""], [{**self.repos[0], "alias": ""}])

    def test_a_shared_name_lists_the_full_identifiers(self):
        err = self._refused(["common"], self.repos)

        self.assertIn("github.com/bob/common", err)
        self.assertIn("gitlab.com/carol/common", err)

    def test_an_alias_that_is_another_repositorys_name_lists_both(self):
        search = {**self.repos[0], "repository": "omni-search", "alias": "os"}
        system = {**self.repos[1], "repository": "os", "alias": "linux"}

        err = self._refused(["os"], [search, system])

        self.assertIn("github.com/alice/omni-search", err)
        self.assertIn("github.com/bob/os", err)
        self.assertEqual(resolve_repos(["linux"], [search, system]), [system])

    def test_two_entries_of_one_repository_are_no_conflict(self):
        entries = [self.repos[0], {**self.repos[0], "ignore": True}]

        self.assertEqual(resolve_repos(["demo"], entries), entries)

    def test_duplicate_identifiers_return_duplicates(self):
        result = resolve_repos(["d", "d"], self.repos)
        self.assertEqual(result, [self.repos[0], self.repos[0]])

    def test_empty_identifiers_returns_empty_list(self):
        result = resolve_repos([], self.repos)
        self.assertEqual(result, [])


if __name__ == "__main__":
    unittest.main()
