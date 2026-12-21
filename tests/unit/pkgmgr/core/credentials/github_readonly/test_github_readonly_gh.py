from __future__ import annotations

import shutil
import unittest
from pathlib import Path

from tests.unit.pkgmgr.core.credentials.github_readonly.cases import (
    GhPassthroughCase,
)
from tests.unit.pkgmgr.core.credentials.github_readonly.github_readonly_fixture import (
    REPO,
)

ORIGIN = "origin"
GH_ARGS = ["pr", "list", "--state", "open"]


class TestGhPassthrough(GhPassthroughCase):
    def clone(self, origin: str) -> Path:
        return self.clone_with(ORIGIN, origin, "clone")

    def test_the_repo_option_picks_the_owner_and_is_not_handed_to_gh(self):
        self.assert_ran_for_owner(
            self.run_gh("--repo", "Octo/demo", "--", *GH_ARGS), GH_ARGS
        )

    def test_a_gh_repo_flag_picks_the_owner(self):
        flags = (
            ["-R", REPO],
            ["--repo", REPO],
            [f"--repo={REPO}"],
            [f"-R{REPO}"],
            [f"-R={REPO}"],
            ["-wR", REPO],
            [f"-wR{REPO}"],
        )
        for flag in flags:
            with self.subTest(flag=flag):
                self.calls.unlink(missing_ok=True)
                args = [*GH_ARGS, *flag]
                self.assert_ran_for_owner(self.run_gh("--", *args), args)

    def test_the_origin_remote_picks_the_owner(self):
        for origin in (
            "git@github.com:Octo/demo.git",
            "https://github.com/octo/demo.git",
            "ssh://git@github.com/octo/demo",
        ):
            with self.subTest(origin=origin):
                self.calls.unlink(missing_ok=True)
                clone = self.clone(origin)
                done = self.run_gh("--", *GH_ARGS, cwd=clone)
                self.assert_ran_for_owner(done, GH_ARGS)
                shutil.rmtree(clone)

    def test_origin_with_a_non_github_remote_beside_it_picks_the_owner(self):
        clone = self.clone(f"https://github.com/{REPO}.git")
        self.git(clone, "remote", "add", "mirror", "https://gitlab.com/acme/x.git")
        self.assert_ran_for_owner(self.run_gh("--", *GH_ARGS, cwd=clone), GH_ARGS)

    def test_a_remote_gh_may_prefer_to_origin_refuses_without_running_gh(self):
        cases = (
            ("upstream", ["remote", "add", "upstream", "git@github.com:octo/fork"]),
            ("gh default", ["config", "remote.origin.gh-resolved", "base"]),
        )
        for label, git_args in cases:
            with self.subTest(case=label):
                clone = self.clone(f"https://github.com/{REPO}.git")
                self.git(clone, *git_args)
                done = self.run_gh("--", *GH_ARGS, cwd=clone)
                self.assert_refused(done, "give --repo OWNER/REPO")
                self.assert_ran_for_owner(
                    self.run_gh("--repo", REPO, "--", *GH_ARGS, cwd=clone), GH_ARGS
                )
                self.calls.unlink()
                shutil.rmtree(clone)

    def test_a_single_github_remote_not_named_origin_refuses(self):
        clone = self.clone_with("upstream", f"https://github.com/{REPO}.git", "clone")
        done = self.run_gh("--", *GH_ARGS, cwd=clone)
        self.assert_refused(done, "give --repo OWNER/REPO")

    def test_gh_repo_picks_the_owner_like_gh_does(self):
        done = self.run_gh("--", *GH_ARGS, env={"GH_REPO": "acme/site"})
        self.assert_refused(done, "no read-only token stored for acme")
        done = self.run_gh("--", *GH_ARGS, env={"GH_REPO": REPO})
        self.assert_ran_for_owner(done, GH_ARGS)

    def test_a_repository_of_another_owner_in_the_gh_args_refuses(self):
        cases = (
            ["api", "repos/acme/site/pulls"],
            ["api", "--method", "GET", "/repos/Acme/site"],
            ["repo", "view", "acme/site"],
            ["repo", "view", "https://github.com/acme/site"],
            [*GH_ARGS, "-R", "acme/site"],
            [*GH_ARGS, "-wR", "acme/site"],
        )
        for gh_args in cases:
            with self.subTest(gh_args=gh_args):
                done = self.run_gh("--repo", REPO, "--", *gh_args)
                self.assert_refused(done, "names another owner than octo")
        done = self.run_gh("--repo", REPO, "--", *GH_ARGS, env={"GH_REPO": "acme/x"})
        self.assert_refused(done, "GH_REPO=acme/x names another owner than octo")

    def test_the_repo_option_refuses_a_clone_gh_would_resolve_to_another_owner(self):
        own = f"git@github.com:{REPO}"
        cases = (
            ("origin", "https://github.com/acme/site.git", []),
            (
                "upstream",
                own,
                [["remote", "add", "upstream", "git@github.com:acme/site.git"]],
            ),
            ("gh default", own, [["config", "remote.origin.gh-resolved", "acme/x"]]),
        )
        for label, origin, extra in cases:
            with self.subTest(case=label):
                clone = self.clone(origin)
                for git_args in extra:
                    self.git(clone, *git_args)
                done = self.run_gh("--repo", REPO, "--", *GH_ARGS, cwd=clone)
                self.assert_refused(done, "names another owner than octo")
                shutil.rmtree(clone)

    def test_a_repository_of_the_same_owner_in_the_gh_args_runs(self):
        cases = (
            ["api", "repos/OCTO/demo/pulls"],
            ["api", "repos/{owner}/{repo}/pulls"],
            ["repo", "view", REPO],
            ["repo", "view", "--web"],
        )
        for gh_args in cases:
            with self.subTest(gh_args=gh_args):
                self.calls.unlink(missing_ok=True)
                done = self.run_gh("--repo", REPO, "--", *gh_args)
                self.assert_ran_for_owner(done, gh_args)

    def test_no_owner_refuses_without_running_gh(self):
        self.assert_refused(self.run_gh("--", *GH_ARGS), "no github.com owner")
        clone = self.clone("https://gitlab.com/octo/demo.git")
        self.assert_refused(
            self.run_gh("--", *GH_ARGS, cwd=clone), "no github.com owner"
        )

    def test_an_owner_without_a_stored_token_refuses_without_running_gh(self):
        done = self.run_gh("--repo", "acme/site", "--", *GH_ARGS)
        self.assert_refused(done, "no read-only token stored for acme")
        done = self.run_gh("--", *GH_ARGS, "-R", "acme/site")
        self.assert_refused(done, "no read-only token stored for acme")

    def test_path_prints_the_owner_dir_or_fails_without_a_token(self):
        done = self.run_cli("path", "--owner", "OCTO")
        self.assertEqual(
            (done.returncode, done.stdout.strip()), (0, str(self.owner_dir))
        )
        done = self.run_cli("path", "--owner", "acme")
        self.assertEqual(done.returncode, 1)
        self.assertEqual(done.stdout, "")


if __name__ == "__main__":
    unittest.main()
