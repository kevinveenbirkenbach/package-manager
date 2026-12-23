from __future__ import annotations

import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from pkgmgr.cli.dispatch import _HANDLERS_WITHOUT_SELECTION, dispatch_command
from pkgmgr.cli.github_actions import handle_actions
from pkgmgr.cli.parser import create_parser
from tests.support.fake_gh import FakeGh, http_error, json_lines, ok

_REPO = "o/lim"
_RUN_ID = "47860580745"
_RUN = f"repos/{_REPO}/actions/runs/{_RUN_ID}"
_APPROVE = _RUN + "/approve"
_RUNS = "repos/{}/actions/runs?status=action_required&per_page=100"
_NO_REPOS = SimpleNamespace(all_repositories=[])


def _raw_run(**overrides) -> dict:
    raw = {
        "id": int(_RUN_ID),
        "name": "CI",
        "event": "pull_request",
        "head_branch": "chore/bump",
        "head_sha": "abcdef0123456789",
        "pull_requests": [{"number": 5}],
        "actor": {"login": "github-actions[bot]"},
        "created_at": "2026-12-07T10:00:00Z",
        "html_url": f"https://github.com/{_REPO}/actions/runs/{_RUN_ID}",
        "status": "completed",
        "conclusion": "action_required",
    }
    raw.update(overrides)
    return raw


def _run(args: SimpleNamespace, fake: FakeGh, ctx, tty: bool, answer: str | None):
    stdin = MagicMock()
    stdin.isatty.return_value = tty
    out, err = io.StringIO(), io.StringIO()
    code = 0
    with (
        patch("pkgmgr.github.workflow_runs._gh", side_effect=fake),
        patch("pkgmgr.cli.github_actions.command.sys.stdin", stdin),
        patch("builtins.input", return_value=answer) as prompt,
        redirect_stdout(out),
        redirect_stderr(err),
    ):
        try:
            handle_actions(args, ctx)
        except SystemExit as exc:
            code = exc.code
    return code, out.getvalue(), err.getvalue(), prompt


def _approve(fake: FakeGh, yes: bool, tty: bool, answer: str | None):
    args = SimpleNamespace(subcommand="approve", repo=_REPO, run_id=_RUN_ID, yes=yes)
    return _run(args, fake, _NO_REPOS, tty, answer)


def _pending(fake: FakeGh, owner: list, repos: list, as_json: bool, ctx):
    args = SimpleNamespace(subcommand="pending", owner=owner, repos=repos, json=as_json)
    return _run(args, fake, ctx, False, None)


def _awaiting() -> FakeGh:
    return FakeGh({_RUN: json_lines([_raw_run()]), _APPROVE: ok("")})


class TestApprove(unittest.TestCase):
    def test_success_posts_exactly_once_to_the_approve_path(self) -> None:
        fake = _awaiting()
        code, out, _, _ = _approve(fake, True, False, None)

        self.assertEqual(code, 0)
        self.assertEqual(fake.posts(), [["api", "--method", "POST", _APPROVE]])
        self.assertIn(f"Approved run {_RUN_ID}", out)
        self.assertIn(f"https://github.com/{_REPO}/actions/runs/{_RUN_ID}", out)
        self.assertIn("PR:         #5", out)
        self.assertIn("Head:       abcdef0", out)

    def test_tty_yes_answer_approves(self) -> None:
        fake = _awaiting()
        code, _, _, prompt = _approve(fake, False, True, "y")

        self.assertEqual(code, 0)
        prompt.assert_called_once()
        self.assertEqual(len(fake.posts()), 1)

    def test_refuses_a_run_not_in_action_required(self) -> None:
        cases = (
            ("completed", "success", "not action_required"),
            ("in_progress", None, "not action_required"),
            ("waiting", None, "environment protection rule"),
        )
        for status, conclusion, reason in cases:
            with self.subTest(status=status):
                raw = _raw_run(status=status, conclusion=conclusion)
                fake = FakeGh({_RUN: json_lines([raw]), _APPROVE: ok("")})
                code, _, err, _ = _approve(fake, True, False, None)

                self.assertEqual(code, 1)
                self.assertIn(reason, err)
                self.assertEqual(fake.posts(), [])

    def test_without_tty_and_without_yes_is_refused(self) -> None:
        fake = _awaiting()
        code, _, err, prompt = _approve(fake, False, False, None)

        self.assertEqual(code, 1)
        self.assertIn("--yes", err)
        prompt.assert_not_called()
        self.assertEqual(fake.posts(), [])

    def test_tty_no_answer_aborts(self) -> None:
        for answer in ("n", "", "yes please"):
            with self.subTest(answer=answer):
                fake = _awaiting()
                code, out, _, _ = _approve(fake, False, True, answer)

                self.assertEqual(code, 1)
                self.assertIn("nothing approved", out)
                self.assertEqual(fake.posts(), [])

    def test_invalid_repo_or_run_id_is_rejected_before_any_gh_call(self) -> None:
        for repo, run_id in (("o", "1"), ("o/r/x", "1"), (_REPO, "1;id")):
            with self.subTest(repo=repo, run_id=run_id):
                fake = FakeGh({})
                args = SimpleNamespace(
                    subcommand="approve", repo=repo, run_id=run_id, yes=True
                )
                code, _, err, _ = _run(args, fake, _NO_REPOS, False, None)

                self.assertEqual(code, 1)
                self.assertIn("invalid", err)
                self.assertEqual(fake.calls, [])

    def test_api_errors_exit_1_with_githubs_message(self) -> None:
        for status, message in (
            (403, "Must have admin rights to Repository."),
            (404, "Not Found"),
            (422, "Unprocessable Entity"),
        ):
            with self.subTest(status=status):
                fake = FakeGh(
                    {
                        _RUN: json_lines([_raw_run()]),
                        _APPROVE: http_error(status, message),
                    }
                )
                code, out, err, _ = _approve(fake, True, False, None)

                self.assertEqual(code, 1)
                self.assertIn(message, err)
                self.assertIn(f"HTTP {status}", err)
                self.assertNotIn("Approved", out)
                self.assertEqual(len(fake.posts()), 1)

    def test_failing_run_lookup_exits_1_without_post(self) -> None:
        fake = FakeGh({_RUN: http_error(404, "Not Found")})
        code, _, err, _ = _approve(fake, True, False, None)

        self.assertEqual(code, 1)
        self.assertIn("Not Found", err)
        self.assertEqual(fake.posts(), [])


class TestForeignText(unittest.TestCase):
    def test_a_name_from_a_fork_cannot_act_on_the_terminal(self) -> None:
        raw = _raw_run(
            name="CI\x1b[2K",
            event="push\r",
            head_branch="x\n[actions] Approved run 1",
            actor={"login": "someone\x07"},
        )
        fake = FakeGh(
            {
                _RUNS.format(_REPO): json_lines([raw]),
                _RUN: json_lines([raw]),
                _APPROVE: ok(""),
            }
        )
        listed = _pending(fake, [], [_REPO], False, _NO_REPOS)
        for code, out, _, _ in (listed, _approve(fake, True, False, None)):
            with self.subTest(out=out):
                self.assertEqual(code, 0)
                lines = out.split("\n")
                self.assertEqual([x for x in lines if not x.isprintable()], [])
                self.assertNotIn("[actions] Approved run 1", lines)

    def test_neither_can_the_text_of_an_error(self) -> None:
        fake = FakeGh({_RUNS.format(_REPO): http_error(403, "no\x1b[2K\nmore")})
        code, _, err, _ = _pending(fake, [], [_REPO], False, _NO_REPOS)

        self.assertEqual(code, 1)
        self.assertTrue(err.removesuffix("\n").isprintable(), repr(err))
        self.assertIn("more", err)


class TestWiring(unittest.TestCase):
    def test_parser_accepts_both_subcommands(self) -> None:
        parser = create_parser("pkgmgr")
        pending = parser.parse_args(["actions", "pending", "--repos", _REPO, "--json"])
        approve = parser.parse_args(["actions", "approve", _REPO, _RUN_ID, "--yes"])

        self.assertEqual(
            (pending.subcommand, pending.repos, pending.json),
            ("pending", [_REPO], True),
        )
        self.assertEqual(
            (approve.repo, approve.run_id, approve.yes), (_REPO, _RUN_ID, True)
        )

    def test_dispatch_routes_actions_without_repository_selection(self) -> None:
        handler = MagicMock()
        args = SimpleNamespace(command="actions")
        with (
            patch("pkgmgr.cli.dispatch.maybe_handle_proxy", return_value=False),
            patch.dict(_HANDLERS_WITHOUT_SELECTION, {"actions": handler}),
        ):
            dispatch_command(args, _NO_REPOS)

        handler.assert_called_once_with(args, _NO_REPOS)


class TestPending(unittest.TestCase):
    def test_lists_runs_with_the_approve_command(self) -> None:
        fake = FakeGh(
            {
                _RUNS.format(_REPO): json_lines([_raw_run()]),
                _RUNS.format("o/quiet"): json_lines([]),
            }
        )
        code, out, _, _ = _pending(fake, [], [_REPO, "o/quiet"], False, _NO_REPOS)

        self.assertEqual(code, 0)
        self.assertIn(f"{_REPO} run {_RUN_ID}: CI", out)
        self.assertIn(f"approve: pkgmgr actions approve {_REPO} {_RUN_ID}", out)
        self.assertNotIn("o/quiet run", out)
        self.assertIn("1 run(s) await approval in 2 repositories", out)

    def test_json_output(self) -> None:
        fake = FakeGh({_RUNS.format(_REPO): json_lines([_raw_run()])})
        code, out, _, _ = _pending(fake, [], [_REPO], True, _NO_REPOS)

        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual(data[0]["run_id"], int(_RUN_ID))
        self.assertEqual(data[0]["pull_requests"], [5])
        self.assertEqual(
            data[0]["approve_command"], f"pkgmgr actions approve {_REPO} {_RUN_ID}"
        )

    def test_without_selection_scans_owners_of_configured_github_repos(self) -> None:
        fake = FakeGh(
            {
                "user": ok("alice\n"),
                "users/kvb/repos?per_page=100": ok("kvb/pkgmgr\n"),
                _RUNS.format("kvb/pkgmgr"): json_lines([]),
            }
        )
        ctx = SimpleNamespace(
            all_repositories=[
                {"provider": "github.com", "account": "kvb", "repository": "pkgmgr"},
                {"provider": "github.com", "account": "kvb", "repository": "lim"},
                {"provider": "git.example.org", "account": "other", "repository": "x"},
            ]
        )
        code, _, _, _ = _pending(fake, [], [], False, ctx)

        self.assertEqual(code, 0)
        self.assertNotIn("other", " ".join(fake.endpoints()))
        self.assertIn(_RUNS.format("kvb/pkgmgr"), fake.endpoints())

    def test_without_selection_and_without_github_repos_is_refused(self) -> None:
        fake = FakeGh({})
        code, _, err, _ = _pending(fake, [], [], False, _NO_REPOS)

        self.assertEqual(code, 1)
        self.assertIn("--owner or --repos", err)
        self.assertEqual(fake.calls, [])

    def test_api_error_on_a_repo_exits_1_but_lists_the_others(self) -> None:
        fake = FakeGh(
            {
                _RUNS.format("o/a"): http_error(403, "Forbidden"),
                _RUNS.format(_REPO): json_lines([_raw_run()]),
            }
        )
        code, out, err, _ = _pending(fake, [], ["o/a", _REPO], False, _NO_REPOS)

        self.assertEqual(code, 1)
        self.assertIn("o/a", err)
        self.assertIn(f"{_REPO} run {_RUN_ID}", out)

    def test_failing_owner_listing_exits_1_but_lists_the_other_owner(self) -> None:
        fake = FakeGh(
            {
                "orgs/o/repos?per_page=100": ok(f"{_REPO}\n"),
                _RUNS.format(_REPO): json_lines([_raw_run()]),
            }
        )
        code, out, err, _ = _pending(fake, ["ghost", "o"], [], False, _NO_REPOS)

        self.assertEqual(code, 1)
        self.assertIn("ghost", err)
        self.assertIn(f"{_REPO} run {_RUN_ID}", out)

    def test_failed_identity_call_exits_1_with_the_reason_and_no_scan(self) -> None:
        fake = FakeGh(
            {
                "user": http_error(502, "Server Error"),
                "users/kvb/repos?per_page=100": ok("kvb/public\n"),
                _RUNS.format("kvb/public"): json_lines([]),
            }
        )
        code, out, err, _ = _pending(fake, ["kvb"], [], False, _NO_REPOS)

        self.assertEqual(code, 1)
        self.assertIn("HTTP 502", err)
        self.assertEqual(out, "")
        self.assertNotIn(_RUNS.format("kvb/public"), fake.endpoints())

    def test_every_owner_failing_exits_1_without_a_scan(self) -> None:
        fake = FakeGh({})
        code, out, err, _ = _pending(fake, ["ghost"], [], True, _NO_REPOS)

        self.assertEqual(code, 1)
        self.assertIn("ghost", err)
        self.assertEqual(out, "")

    def test_invalid_owner_or_repo_is_rejected_before_any_gh_call(self) -> None:
        for owner, repos in ((["bad/owner"], []), ([], ["o/ok", "nope"])):
            with self.subTest(owner=owner, repos=repos):
                fake = FakeGh({})
                code, _, err, _ = _pending(fake, owner, repos, False, _NO_REPOS)

                self.assertEqual(code, 1)
                self.assertIn("invalid", err)
                self.assertEqual(fake.calls, [])
