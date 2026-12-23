from __future__ import annotations

import unittest
from unittest.mock import patch

from pkgmgr.github.workflow_runs import (
    WorkflowRunError,
    collect_pending,
    get_run,
    owner_repositories,
    shown,
    validate_repo,
    validate_run_id,
)
from tests.support.fake_gh import FakeGh, http_error, json_lines, ok

_RUNS = "repos/{}/actions/runs?status=action_required&per_page=100"


def _raw_run(run_id: int, **overrides) -> dict:
    raw = {
        "id": run_id,
        "name": "CI",
        "event": "pull_request",
        "head_branch": "update_flake_lock_action",
        "head_sha": "602b7b8fed75fcf069218edb55d9eaefcd2b7a7f",
        "pull_requests": [{"number": 5}],
        "actor": {"login": "github-actions[bot]"},
        "created_at": "2026-11-09T05:14:39Z",
        "html_url": f"https://github.com/o/r/actions/runs/{run_id}",
        "status": "completed",
        "conclusion": "action_required",
    }
    raw.update(overrides)
    return raw


def _patched(fake: FakeGh):
    return patch("pkgmgr.github.workflow_runs._gh", side_effect=fake)


class TestCollectPending(unittest.TestCase):
    def test_lists_runs_across_repos_including_one_without_runs(self) -> None:
        fake = FakeGh(
            {
                _RUNS.format("o/lim"): json_lines([_raw_run(47860580745)]),
                _RUNS.format("o/empty"): json_lines([]),
            }
        )
        with _patched(fake):
            runs, errors = collect_pending(["o/lim", "o/empty"])

        self.assertEqual(errors, [])
        self.assertEqual([(r.repo, r.run_id) for r in runs], [("o/lim", 47860580745)])
        run = runs[0]
        self.assertEqual(run.pull_requests, (5,))
        self.assertEqual(run.actor, "github-actions[bot]")
        self.assertEqual(
            run.approve_command, "pkgmgr actions approve o/lim 47860580745"
        )

    def test_failing_repo_is_reported_and_the_rest_still_listed(self) -> None:
        fake = FakeGh(
            {
                _RUNS.format("o/a"): http_error(403, "Resource not accessible"),
                _RUNS.format("o/b"): json_lines([_raw_run(2)]),
            }
        )
        with _patched(fake):
            runs, errors = collect_pending(["o/a", "o/b"])

        self.assertEqual([r.run_id for r in runs], [2])
        self.assertEqual(len(errors), 1)
        self.assertEqual(errors[0][0], "o/a")
        self.assertIn("Resource not accessible", errors[0][1])

    def test_empty_pull_requests_falls_back_to_open_prs_of_the_head_commit(
        self,
    ) -> None:
        sha = "602b7b8fed75fcf069218edb55d9eaefcd2b7a7f"
        fake = FakeGh(
            {
                _RUNS.format("o/r"): json_lines([_raw_run(1, pull_requests=[])]),
                f"repos/o/r/commits/{sha}/pulls": ok("5\n"),
            }
        )
        with _patched(fake):
            runs, _ = collect_pending(["o/r"])

        self.assertEqual(runs[0].pull_requests, (5,))

    def test_push_run_without_prs_does_no_pr_lookup(self) -> None:
        fake = FakeGh(
            {
                _RUNS.format("o/r"): json_lines(
                    [_raw_run(1, event="push", pull_requests=[])]
                )
            }
        )
        with _patched(fake):
            runs, _ = collect_pending(["o/r"])

        self.assertEqual(runs[0].pull_requests, ())
        self.assertEqual(fake.endpoints(), [_RUNS.format("o/r")])

    def test_null_pull_requests_count_as_none_and_stop_no_repo(self) -> None:
        fake = FakeGh(
            {
                _RUNS.format("o/null"): json_lines(
                    [_raw_run(1, event="push", pull_requests=None)]
                ),
                _RUNS.format("o/other"): json_lines([_raw_run(2)]),
            }
        )
        with _patched(fake):
            runs, errors = collect_pending(["o/null", "o/other"])

        self.assertEqual(errors, [])
        self.assertEqual(
            [(run.run_id, run.pull_requests) for run in runs], [(1, ()), (2, (5,))]
        )


class TestOwnerRepositories(unittest.TestCase):
    def test_org_listing_is_used_when_it_works(self) -> None:
        fake = FakeGh({"orgs/acme/repos?per_page=100": ok("acme/b\nacme/a\n")})
        with _patched(fake):
            self.assertEqual(owner_repositories("acme"), ["acme/a", "acme/b"])
        self.assertEqual(fake.endpoints(), ["orgs/acme/repos?per_page=100"])

    def test_user_listing_is_the_fallback_for_a_user(self) -> None:
        fake = FakeGh(
            {"user": ok("alice\n"), "users/kvb/repos?per_page=100": ok("kvb/x\n")}
        )
        with _patched(fake):
            self.assertEqual(owner_repositories("kvb"), ["kvb/x"])

    def test_failed_identity_call_raises_instead_of_listing_only_public_repos(
        self,
    ) -> None:
        fake = FakeGh(
            {
                "user": http_error(502, "Server Error"),
                "users/kvb/repos?per_page=100": ok("kvb/public\n"),
            }
        )
        with (
            _patched(fake),
            self.assertRaisesRegex(WorkflowRunError, r"gh api user: .*HTTP 502"),
        ):
            owner_repositories("kvb")

    def test_failed_org_listing_raises_instead_of_listing_only_public_repos(
        self,
    ) -> None:
        for status in (403, 502):
            fake = FakeGh(
                {
                    "orgs/acme/repos?per_page=100": http_error(status, "refused"),
                    "user": ok("alice\n"),
                    "users/acme/repos?per_page=100": ok("acme/public\n"),
                }
            )
            with (
                self.subTest(status=status),
                _patched(fake),
                self.assertRaisesRegex(WorkflowRunError, f"HTTP {status}"),
            ):
                owner_repositories("acme")

    def test_own_login_lists_private_repos_of_that_owner_only(self) -> None:
        fake = FakeGh(
            {
                "user": ok("KVB\n"),
                "user/repos?affiliation=owner&per_page=100": ok(
                    "kvb/private\nother/shared\nkvb/public\n"
                ),
                "users/kvb/repos?per_page=100": ok("kvb/public\n"),
            }
        )
        with _patched(fake):
            self.assertEqual(owner_repositories("kvb"), ["kvb/private", "kvb/public"])

    def test_other_users_listing_keeps_the_public_users_endpoint(self) -> None:
        fake = FakeGh(
            {
                "user": ok("kvb\n"),
                "user/repos?affiliation=owner&per_page=100": ok("kvb/private\n"),
                "users/alice/repos?per_page=100": ok("alice/x\n"),
            }
        )
        with _patched(fake):
            self.assertEqual(owner_repositories("alice"), ["alice/x"])

    def test_a_token_without_a_user_is_told_to_name_the_repositories(self) -> None:
        fake = FakeGh(
            {"user": http_error(403, "Resource not accessible by integration")}
        )
        with _patched(fake), self.assertRaisesRegex(WorkflowRunError, "--repos"):
            owner_repositories("kvb")

    def test_both_listings_failing_raises(self) -> None:
        with _patched(FakeGh({})), self.assertRaises(WorkflowRunError):
            owner_repositories("ghost")


class TestValidation(unittest.TestCase):
    def test_invalid_repos_are_rejected(self) -> None:
        for repo in ("o", "o/", "/r", "o/r/x", "o/..", "-o/r", "o/r;rm", "o r/x"):
            with self.subTest(repo=repo), self.assertRaises(WorkflowRunError):
                validate_repo(repo)

    def test_valid_repo_passes(self) -> None:
        self.assertEqual(
            validate_repo("infinito-nexus/core.x_y"), "infinito-nexus/core.x_y"
        )

    def test_invalid_run_ids_are_rejected(self) -> None:
        for run_id in ("", "12a", "-1", "1 2", "١٢", "1/approve"):
            with self.subTest(run_id=run_id), self.assertRaises(WorkflowRunError):
                validate_run_id(run_id)

    def test_get_run_validates_before_any_gh_call(self) -> None:
        fake = FakeGh({})
        with _patched(fake):
            for repo, run_id in (("bad", "1"), ("o/r", "x1")):
                with (
                    self.subTest(repo=repo, run_id=run_id),
                    self.assertRaises(WorkflowRunError),
                ):
                    get_run(repo, run_id)
        self.assertEqual(fake.calls, [])

    def test_missing_gh_binary_raises(self) -> None:
        with (
            patch(
                "pkgmgr.github.workflow_runs.subprocess.run",
                side_effect=FileNotFoundError("gh"),
            ),
            self.assertRaisesRegex(WorkflowRunError, "not installed"),
        ):
            get_run("o/r", "1")


class TestShown(unittest.TestCase):
    def test_null_and_empty_show_a_dash(self) -> None:
        self.assertEqual([shown(None), shown(""), shown("main")], ["-", "-", "main"])
