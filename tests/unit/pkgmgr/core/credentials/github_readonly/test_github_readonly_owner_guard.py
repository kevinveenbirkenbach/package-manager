from __future__ import annotations

import unittest
from pathlib import Path

from tests.unit.pkgmgr.core.credentials.github_readonly.cases import (
    GhPassthroughCase,
)
from tests.unit.pkgmgr.core.credentials.github_readonly.github_readonly_fixture import (
    OWNER,
    REPO,
)

ANOTHER = "names another owner than octo"
OTHER_REPO = "acme/site"


class TestOwnerGuard(GhPassthroughCase):
    def clone(self, origin: str, name: str) -> Path:
        return self.clone_with("origin", origin, name)

    def assert_ran(self, done, gh_args: list[str]) -> None:
        self.assert_ran_for_owner(done, gh_args)

    def test_another_owner_named_anywhere_in_the_gh_args_refuses(self):
        cases = (
            ["issue", "view", f"https://github.com/{OTHER_REPO}/issues/1"],
            ["pr", "view", f"https://www.github.com/{OTHER_REPO}/pull/2"],
            ["pr", "checkout", f"github.com/{OTHER_REPO}/pull/2"],
            ["repo", "list", "acme"],
            ["repo", "view", "--json", "name", OTHER_REPO],
            ["repo", "view", "--unknown", "octo/x", OTHER_REPO],
            ["api", "/orgs/acme"],
            ["api", "orgs/acme/members"],
            ["api", "/users/acme/repos"],
            ["api", "--", f"repos/{OTHER_REPO}"],
            ["api", "-X", "GET", f"https://api.github.com/repos/{OTHER_REPO}"],
            ["secret", "list", "--org", "acme"],
            ["project", "list", "--owner=acme"],
            ["issue", "list", "--unknown", "-R", OTHER_REPO],
            ["issue", "list", "--unknown", "--", "-R", OTHER_REPO],
        )
        for gh_args in cases:
            with self.subTest(gh_args=gh_args):
                self.assert_refused(
                    self.run_gh("--repo", REPO, "--", *gh_args), ANOTHER
                )

    def test_commands_whose_owner_cannot_be_proven_refuse(self):
        cases = (
            (["api", "graphql", "-f", "query=x"], "graphql"),
            (["api", "/graphql"], "graphql"),
            (["api", "search/code?q=org:acme"], "cannot tell which owner"),
            (["api", "repositories/1"], "cannot tell which owner"),
            (["search", "repos", "--owner", OWNER], "reads across owners"),
            (["status"], "reads across owners"),
            (["repo", "view", "demo"], "names no owner"),
        )
        for gh_args, needle in cases:
            with self.subTest(gh_args=gh_args):
                self.assert_refused(self.run_gh("--repo", REPO, "--", *gh_args), needle)

    def test_a_flag_in_front_of_the_gh_command_refuses(self):
        cases = (
            ["-X", "GET", "api", f"repos/{OTHER_REPO}"],
            ["-X", "POST", "api", "graphql", "-f", "query=x"],
            ["-L", "5", "search", "repos", "linux"],
            ["-L", "5", "status"],
            ["--json", "name", "repo", "view", OTHER_REPO],
            ["--json", "name", "repo", "view", "demo"],
            ["--help", "api", f"repos/{OTHER_REPO}"],
        )
        for gh_args in cases:
            with self.subTest(gh_args=gh_args):
                self.assert_refused(
                    self.run_gh("--repo", REPO, "--", *gh_args),
                    "put the gh command first",
                )

    def test_a_lone_help_or_version_flag_runs(self):
        for flag in ("--help", "--version"):
            with self.subTest(flag=flag):
                self.assert_ran(self.run_gh("--repo", REPO, "--", flag), [flag])

    def test_the_value_of_another_flag_is_no_repo_flag(self):
        clone = self.clone(f"https://github.com/{OTHER_REPO}.git", "clone")
        done = self.run_gh(
            "--repo", REPO, "--", "issue", "list", "--search", "-Rocto/x", cwd=clone
        )
        self.assert_refused(done, ANOTHER)

    def test_a_github_subdomain_remote_counts_as_github(self):
        origins = (
            f"git@ssh.github.com:{OTHER_REPO}.git",
            f"https://www.github.com/{OTHER_REPO}",
        )
        for index, origin in enumerate(origins):
            with self.subTest(origin=origin):
                clone = self.clone(origin, f"clone-{index}")
                done = self.run_gh("--repo", REPO, "--", "pr", "list", cwd=clone)
                self.assert_refused(done, ANOTHER)
        clone = self.clone(f"ssh://git@ssh.github.com:443/{REPO}", "clone-own")
        self.assert_ran(self.run_gh("--", "pr", "list", cwd=clone), ["pr", "list"])

    def test_the_same_owner_named_in_the_gh_args_runs(self):
        cases = (
            ["issue", "view", f"https://github.com/{REPO}/issues/1"],
            ["repo", "list", OWNER],
            ["repo", "view", "--json", "name", REPO],
            ["repo", "clone", REPO, "./copy", "--", "--depth", "1"],
            ["api", "/orgs/octo"],
            ["api", "--paginate", "-X", "GET", f"repos/{REPO}/pulls"],
            ["api", "user"],
            ["secret", "list", "--org", OWNER],
        )
        for gh_args in cases:
            with self.subTest(gh_args=gh_args):
                self.assert_ran(self.run_gh("--repo", REPO, "--", *gh_args), gh_args)


if __name__ == "__main__":
    unittest.main()
