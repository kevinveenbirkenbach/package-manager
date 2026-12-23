from __future__ import annotations

import unittest
from pathlib import Path

from pkgmgr.core.credentials.github_readonly.guard.owners import COMMANDS
from tests.unit.pkgmgr.core.credentials.github_readonly.cases import (
    GhPassthroughCase,
)
from tests.unit.pkgmgr.core.credentials.github_readonly.github_readonly_fixture import (
    OWNER,
    REPO,
)

ANOTHER = "names another owner than octo"
ONLY_THESE = "Only these commands run"
OTHER_REPO = "acme/site"
ELSEWHERE = (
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
    ["issue", "develop", "1", "-l", "-R", OTHER_REPO],
    ["issue", "develop", "1", "--branch-repo", OTHER_REPO],
    ["pr", "merge", "1", "-s", "-R", OTHER_REPO],
    ["project", "copy", "1", "--source-owner", "acme"],
    ["project", "copy", "1", "--target-owner=acme"],
    ["repo", "edit", "--template", OTHER_REPO],
    ["repo", "sync", REPO, "-s", OTHER_REPO],
    ["repo", "sync", REPO, f"--source={OTHER_REPO}"],
    ["workflow", "run", "ci.yml", "--json", "-R", OTHER_REPO],
    ["pr", "diff", "5", "--exclude", "-t", "--repo", OTHER_REPO],
    ["issue", "list", "-a", "-t", "-R", OTHER_REPO],
    ["issue", "list", "-l", "-t", "-R", OTHER_REPO],
    ["issue", "view", f"https://api.github.com/repos/{OTHER_REPO}/issues/1"],
    ["repo", "edit", "-h", OTHER_REPO],
    ["repo", "sync", REPO, f"-s={OTHER_REPO}"],
    ["repo", "sync", REPO, f"-s{OTHER_REPO}"],
    ["repo", "create", "octo/new", "--private", f"-p{OTHER_REPO}"],
    ["repo", "create", "octo/new", f"--template={OTHER_REPO}"],
    ["repo", "view", "--unknown", "octo/x", "jane_acme/site"],
    ["repo", "clone", "--unknown", "octo/x", OTHER_REPO],
    ["label", "clone", OTHER_REPO],
    ["label", "clone", "--force", OTHER_REPO, "-R", REPO],
    ["issue", "transfer", "5", OTHER_REPO],
    ["issue", "list", "--search", f"is:open repo:{OTHER_REPO}"],
    ["pr", "list", "-S", "org:acme"],
    ["pr", "list", "-Suser:acme"],
    ["secret", "set", "X", "--org", OWNER, "--repos", f"demo,{OTHER_REPO}"],
    ["variable", "set", "X", "-r", OTHER_REPO],
)


class TestOwnerGuard(GhPassthroughCase):
    def clone(self, origin: str, name: str) -> Path:
        return self.clone_with("origin", origin, name)

    def assert_ran(self, done, gh_args: list[str]) -> None:
        self.assert_ran_for_owner(done, gh_args)

    def test_another_owner_named_anywhere_in_the_gh_args_refuses(self):
        for gh_args in ELSEWHERE:
            with self.subTest(gh_args=gh_args):
                self.assert_refused(
                    self.run_gh("--repo", REPO, "--", *gh_args), ANOTHER
                )

    def test_commands_the_guard_cannot_vouch_for_refuse(self):
        cases = (
            (["api", "graphql", "-f", "query=x"], "graphql"),
            (["api", "/graphql"], "graphql"),
            (["api", "search/code?q=org:acme"], "cannot tell which owner"),
            (["api", "repositories/1"], "cannot tell which owner"),
            (["api", f"repos/{REPO}/../../{OTHER_REPO}"], "cannot tell which owner"),
            (["api", "user/%2E%2E/orgs/acme"], "cannot tell which owner"),
            (["search", "repos", "--owner", OWNER], "reads across owners"),
            (["status"], "reads across owners"),
            (["repo", "view", "demo"], "names no owner"),
            (["repo", "view", "https://[octo/demo"], "names no owner"),
            (["issue", "list", "-R", "demo"], "names no owner"),
            (["api", "user/583231/repos"], "cannot tell which owner"),
            (["gist", "view", "1"], ONLY_THESE),
            (["auth", "token"], ONLY_THESE),
            (["auth", "status", "--show-token"], ONLY_THESE),
            (["config", "get", "oauth_token"], ONLY_THESE),
            (["alias", "set", "x", "pr list"], ONLY_THESE),
            (["extension", "exec", "x"], ONLY_THESE),
            (["not-a-gh-command"], ONLY_THESE),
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
            ["repo", "-u", "license", "clone", OTHER_REPO],
            ["repo", "--template", "license", "view", OTHER_REPO],
            ["repo", "--topic", "license", "list", "acme"],
        )
        for gh_args in cases:
            with self.subTest(gh_args=gh_args):
                self.assert_refused(
                    self.run_gh("--repo", REPO, "--", *gh_args),
                    "put the gh command first",
                )

    def test_a_lone_help_or_version_flag_runs(self):
        for gh_args in (["-h"], ["--help"], ["--version"], ["repo", "--help"]):
            with self.subTest(gh_args=gh_args):
                self.assert_ran(self.run_gh("--repo", REPO, "--", *gh_args), gh_args)

    def test_each_command_that_works_on_a_repository_runs(self):
        for command in COMMANDS:
            if command not in ("api", "repo"):
                gh_args = [command, "list", "-R", REPO]
                with self.subTest(command=command):
                    self.assert_ran(self.run_gh("--", *gh_args), gh_args)

    def test_the_last_repo_flag_counts_like_in_gh(self):
        clone = self.clone(f"https://github.com/{OTHER_REPO}.git", "clone")
        gh_args = ["issue", "list", "-R", REPO, "--repo="]
        done = self.run_gh("--", *gh_args, cwd=clone)
        self.assert_refused(done, "names another owner than acme")

    def test_the_value_of_another_flag_is_no_repo_flag(self):
        clone = self.clone(f"https://github.com/{OTHER_REPO}.git", "clone")
        done = self.run_gh(
            "--repo", REPO, "--", "issue", "list", "--search", "-Rocto/x", cwd=clone
        )
        self.assert_refused(done, ANOTHER)

    def test_a_github_subdomain_remote_counts_as_github(self):
        origins = (
            f"git@ssh.github.com:{OTHER_REPO}.git",
            f"git@github.com:/{OTHER_REPO}.git",
            f"https://www.github.com/{OTHER_REPO}",
        )
        for index, origin in enumerate(origins):
            with self.subTest(origin=origin):
                clone = self.clone(origin, f"clone-{index}")
                done = self.run_gh("--repo", REPO, "--", "pr", "list", cwd=clone)
                self.assert_refused(done, ANOTHER)
        clone = self.clone(f"ssh://git@ssh.github.com:443/{REPO}", "clone-own")
        self.assert_ran(self.run_gh("--", "pr", "list", cwd=clone), ["pr", "list"])

    def test_the_remote_of_a_partial_clone_counts(self):
        for repo, name in ((OTHER_REPO, "other"), (REPO, "own")):
            clone = self.clone(f"https://github.com/{repo}.git", name)
            self.git(clone, "config", "remote.origin.promisor", "true")
            self.git(clone, "config", "remote.origin.partialclonefilter", "blob:none")
        other = self.run_gh("--repo", REPO, "--", "pr", "list", cwd=self.base / "other")
        self.assert_refused(other, ANOTHER)
        own = self.run_gh("--", "pr", "list", cwd=self.base / "own")
        self.assert_ran(own, ["pr", "list"])

    def test_a_remote_that_only_pushes_to_github_counts(self):
        clone = self.clone("/srv/git/site.git", "clone")
        push = f"https://github.com/{OTHER_REPO}.git"
        self.git(clone, "remote", "set-url", "--push", "origin", push)
        done = self.run_gh("--repo", REPO, "--", "pr", "list", cwd=clone)
        self.assert_refused(done, ANOTHER)

    def test_gh_repo_is_not_read_by_the_repo_command(self):
        clone = self.clone(f"https://github.com/{OTHER_REPO}.git", "clone")
        env = {"GH_REPO": REPO}
        done = self.run_gh("--", "repo", "view", cwd=clone, env=env)
        self.assert_refused(done, ANOTHER)
        listed = self.run_gh("--", "pr", "list", cwd=clone, env=env)
        self.assert_ran(listed, ["pr", "list"])

    def test_gh_reads_the_clone_that_was_checked(self):
        own = self.clone(f"https://github.com/{REPO}.git", "own")
        other = self.clone(f"https://github.com/{OTHER_REPO}.git", "other")
        env = {"GIT_DIR": str(other / ".git"), "GIT_WORK_TREE": str(other)}
        done = self.run_gh("--", "pr", "list", cwd=own, env=env)
        self.assert_ran(done, ["pr", "list"])

    def test_a_command_that_names_no_other_owner_runs(self):
        cases = (
            ["help", "pr"],
            ["version"],
            ["issue", "list", "-s", "closed"],
            ["issue", "list", "-aoctocat"],
            ["pr", "list", "-sopen"],
            ["issue", "list", "-l", "bug", "-R", REPO],
            ["workflow", "list", "--json", "name"],
            ["issue", "view", f"https://github.com/{REPO}/issues/1"],
            ["repo", "list", OWNER],
            ["repo", "view", "--json", "name", REPO],
            ["repo", "ls", OWNER],
            ["repo", "view", "--json", "name", "--template", "{{.name}}", REPO],
            ["repo", "list", OWNER, "--template", "{{.name}}/{{.owner}}"],
            ["repo", "read-file", "README.md", "--repo", REPO],
            ["repo", "read-dir", "docs/guides", "--repo", REPO],
            ["repo", "clone", REPO, "workspace/demo"],
            ["repo", "clone", REPO, "./copy", "--", "--branch", "feature/login"],
            ["api", "/orgs/octo"],
            ["api", "--paginate", "-X", "GET", f"repos/{REPO}/pulls"],
            ["api", f"repos/{REPO}/contents/.github?ref=../x"],
            ["api", "user"],
            ["secret", "list", "--org", OWNER],
            ["secret", "set", "X", "--org", OWNER, "--repos", f"demo,{REPO}"],
            ["label", "clone", REPO],
            ["issue", "transfer", "5", REPO],
            ["issue", "list", "--search", f"repo:{REPO} author:acme"],
            ["pr", "view", "feature/login"],
            ["browse", "src/main.py"],
        )
        for gh_args in cases:
            with self.subTest(gh_args=gh_args):
                self.assert_ran(self.run_gh("--repo", REPO, "--", *gh_args), gh_args)


if __name__ == "__main__":
    unittest.main()
