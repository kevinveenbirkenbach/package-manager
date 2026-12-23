from __future__ import annotations

import copy
import unittest
from typing import Any
from unittest.mock import patch

from pkgmgr.actions.repository.configure.live import LiveError, gh_write
from pkgmgr.actions.repository.configure.plan import Plan, plan
from pkgmgr.actions.repository.configure.secrets import Rotation

from .fake_gh import FORBIDDEN, GITHUB_ORIGIN, FakeGh, Result
from .test_check import DECLARATION, ROUTES, SLUG

ENV = "repos/o/r/environments/updater"
NEW_SECRET = {"name": "NEW", "source": "prompt"}
BOTH_REVIEWERS = [{"type": "User", "id": 7}, {"type": "User", "id": 9}]


class TestPlan(unittest.TestCase):
    def _plan(self, declaration: dict[str, Any], **changes: Any) -> Plan:
        routes = copy.deepcopy(ROUTES)
        routes.update(changes)
        with patch("subprocess.run", FakeGh(routes, GITHUB_ORIGIN)):
            return plan(declaration, SLUG, Rotation((), False), None)

    def test_pinned_id_of_another_repository_stops_before_secrets(self) -> None:
        live_id = ROUTES["repos/o/r"]["id"]
        declaration = {"secrets": [NEW_SECRET]}
        fake = FakeGh(copy.deepcopy(ROUTES), GITHUB_ORIGIN)
        with patch("subprocess.run", fake), self.assertRaises(LiveError):
            plan(declaration, SLUG, Rotation((), False), live_id + 1)
        self.assertFalse([c for c in fake.calls if any("secret" in a for a in c)])
        with patch("subprocess.run", FakeGh(copy.deepcopy(ROUTES), GITHUB_ORIGIN)):
            plan(declaration, SLUG, Rotation((), False), live_id)

    def _writes(self, declaration: dict[str, Any], **changes: Any) -> list[tuple]:
        return [
            (call.method, call.path, call.body)
            for call in self._plan(declaration, **changes).calls
        ]

    def test_matching_repository_plans_no_write(self) -> None:
        result = self._plan(DECLARATION)
        self.assertEqual((result.calls, result.deliveries), ([], []))

    def test_declared_policies_become_a_guided_step(self) -> None:
        result = self._plan(DECLARATION)
        self.assertEqual([str(step) for step in result.guided], ["actions.policies"])
        step = result.guided[0]
        self.assertTrue(step.url.endswith("/o/r/settings/actions"))
        self.assertNotIn("https://", str(step))
        self.assertFalse(any("policies" in line for line in result.skipped))

    def test_no_policies_declared_plans_no_guided_step(self) -> None:
        declaration = {"actions": {"permissions": {"enabled": True}}}
        self.assertEqual(self._plan(declaration).guided, [])

    def test_app_without_access_becomes_a_guided_step(self) -> None:
        declaration = {"apps": [{"name": "merge"}]}
        other = {"user/installations/5/repositories": {"repositories": [{"id": 9}]}}
        cases = (
            ({"installations": []}, {}),
            ({"installations": [{"app_slug": "merge", "id": 5}]}, other),
        )
        for installations, extra in cases:
            with self.subTest(installations):
                routes = {"user/installations": installations, **extra}
                result = self._plan(declaration, **routes)
                self.assertEqual([str(step) for step in result.guided], ["apps[merge]"])
                self.assertEqual(result.calls, [])

    def test_app_with_access_plans_no_guided_step(self) -> None:
        declaration = {"apps": [{"name": "merge"}]}
        routes = {
            "user/installations": {"installations": [{"app_slug": "merge", "id": 5}]},
            "user/installations/5/repositories": {"repositories": [{"id": 42}]},
        }
        self.assertEqual(self._plan(declaration, **routes).guided, [])

    def test_repository_patch_carries_only_the_drifted_keys(self) -> None:
        declaration = {"repository": {"allow_auto_merge": True, "has_wiki": False}}
        live = {"id": 42, "allow_auto_merge": False, "has_wiki": False}
        self.assertEqual(
            self._writes(declaration, **{"repos/o/r": live}),
            [("PATCH", "repos/o/r", {"allow_auto_merge": True})],
        )

    def test_topics_are_written_through_their_own_endpoint(self) -> None:
        declaration = {"repository": {"topics": ["cli", "nix"]}}
        live = {"id": 42, "topics": ["linux", "cli"]}
        self.assertEqual(
            self._writes(declaration, **{"repos/o/r": live}),
            [("PUT", "repos/o/r/topics", {"names": ["linux", "cli", "nix"]})],
        )

    def _archive_plan(self, archived: bool, routes: dict, **extra: Any) -> Plan:
        declaration = {
            "repository": {"archived": archived, "has_wiki": False, "topics": ["cli"]},
            "labels": [{"name": "bug", "color": "d73a4a"}],
            **extra,
        }
        live = {"id": 42, "archived": not archived, "has_wiki": True, "topics": []}
        return self._plan(
            declaration, **{"repos/o/r": live, "repos/o/r/labels": [], **routes}
        )

    def test_archiving_is_the_last_write(self) -> None:
        result = self._archive_plan(True, {}, secrets=[NEW_SECRET])
        self.assertEqual(
            [(call.method, call.path) for call in result.calls],
            [
                ("PATCH", "repos/o/r"),
                ("PUT", "repos/o/r/topics"),
                ("POST", "repos/o/r/labels"),
            ],
        )
        self.assertEqual(result.calls[0].body, {"has_wiki": False})
        self.assertEqual(result.ordered()[-2:], [*result.deliveries, result.archive])
        self.assertEqual(result.archive.body, {"archived": True})

    def test_secrets_wait_while_the_repository_stays_archived(self) -> None:
        declaration = {"repository": {"archived": True}, "secrets": [NEW_SECRET]}
        live = {"id": 42, "archived": True}
        result = self._plan(declaration, **{"repos/o/r": live})
        self.assertEqual((result.calls, result.deliveries), ([], []))
        self.assertEqual(result.holding, ["secrets"])
        self.assertEqual(
            [line.split(":")[0] for line in result.skipped], ["secrets.NEW"]
        )

    def test_stdin_readers_of_a_repository_that_stays_archived_are_held(self) -> None:
        readers = [{"name": n, "source": "stdin"} for n in ("A", "B")]
        declaration = {"repository": {"archived": True}, "secrets": readers}
        result = self._plan(declaration, **{"repos/o/r": {"id": 42, "archived": True}})
        self.assertEqual((result.deliveries, result.holding), ([], ["secrets"]))

    def test_rotating_on_an_archived_repository_is_a_live_error(self) -> None:
        declaration = {"repository": {"archived": True}, "secrets": [NEW_SECRET]}
        routes = copy.deepcopy(ROUTES)
        routes["repos/o/r"] = {"id": 42, "archived": True}
        with (
            patch("subprocess.run", FakeGh(routes, GITHUB_ORIGIN)),
            self.assertRaises(LiveError),
        ):
            plan(declaration, SLUG, Rotation(("NEW",), False), None)

    def test_secrets_follow_an_unarchiving_write(self) -> None:
        result = self._archive_plan(False, {}, secrets=[NEW_SECRET])
        self.assertEqual(result.calls[0].body, {"archived": False})
        self.assertEqual(len(result.deliveries), 1)

    def test_unarchiving_is_the_first_write(self) -> None:
        calls = self._archive_plan(False, {}).calls
        self.assertEqual(calls[0].body, {"archived": False})
        self.assertEqual(calls[1].body, {"has_wiki": False})

    def test_no_archiving_while_a_part_drifts(self) -> None:
        secrets = {"secrets": [NEW_SECRET]}
        environments = {"environments": [{"name": "updater", **secrets}]}
        cases = [
            ("labels", {}, {"repos/o/r/labels": FORBIDDEN}),
            ("security", {"security": {"secret_scanning": {"status": "on"}}}, {}),
            ("variables[NEW]", {"variables": [{"name": "NEW"}]}, {}),
            ("secrets", secrets, {"repos/o/r/actions/secrets": FORBIDDEN}),
            (
                "environments[updater].secrets",
                environments,
                {f"{ENV}/secrets": FORBIDDEN},
            ),
        ]
        for part, extra, routes in cases:
            with self.subTest(part=part, routes=routes):
                result = self._archive_plan(True, routes, **extra)
                bodies = [call.body for call in result.calls]
                self.assertNotIn({"archived": True}, bodies)
                self.assertIsNone(result.archive)
                self.assertEqual(result.holding, [part])
                reported = result.skipped[-1]
                self.assertTrue(reported.startswith("repository.archived"))
                self.assertTrue(reported.endswith(part))

    def test_empty_lists_read_nothing_and_hold_nothing(self) -> None:
        forbidden = {
            "repos/o/r/labels": FORBIDDEN,
            "repos/o/r/actions/secrets": FORBIDDEN,
            "repos/o/r/actions/variables": FORBIDDEN,
            f"{ENV}/secrets": FORBIDDEN,
            f"{ENV}/variables": FORBIDDEN,
        }
        empty = {"secrets": [], "variables": []}
        result = self._archive_plan(
            True,
            forbidden,
            labels=[],
            environments=[{"name": "updater", **empty}],
            **empty,
        )
        self.assertEqual(result.holding, [])
        self.assertEqual(result.archive.body, {"archived": True})

    def test_archiving_despite_unmanaged_parts_and_present_secrets(self) -> None:
        result = self._archive_plan(
            True,
            {},
            apps=[{"name": "renovate"}],
            actions={"policies": {}},
            secrets=[{"name": "token", "source": "prompt"}],
        )
        self.assertEqual(result.archive.body, {"archived": True})
        self.assertEqual(result.deliveries, [])
        self.assertEqual(result.holding, [])
        self.assertEqual(
            sorted(str(step) for step in result.guided),
            ["actions.policies", "apps[renovate]"],
        )

    def test_missing_items_are_created(self) -> None:
        routes = {path: None for path in ROUTES if path.startswith(ENV)}
        routes["repos/o/r/branches/main/protection"] = None
        routes["repos/o/r/labels"] = []
        writes = self._writes(DECLARATION, **routes)
        protection = DECLARATION["branches"][0]["protection"]
        self.assertEqual(
            writes,
            [
                ("PUT", "repos/o/r/branches/main/protection", protection),
                (
                    "PUT",
                    ENV,
                    {"wait_timer": 0, "reviewers": [{"type": "User", "id": 7}]},
                ),
                ("POST", f"{ENV}/variables", {"name": "MODE", "value": "auto"}),
                (
                    "POST",
                    "repos/o/r/labels",
                    {"name": "bug", "color": "d73a4a", "description": "Broken"},
                ),
            ],
        )

    def test_changed_items_are_updated_in_place(self) -> None:
        changes = {
            "repos/o/r/labels": [
                {"name": "bug", "color": "000000", "description": "Broken"}
            ],
            "repos/o/r/actions/variables": {
                "variables": [{"name": "LEVEL", "value": "1"}]
            },
            "repos/o/r/actions/permissions": {"enabled": False},
        }
        writes = self._writes(DECLARATION, **changes)
        self.assertEqual(
            [(method, path) for method, path, _ in writes],
            [
                ("PATCH", "repos/o/r/labels/bug"),
                ("PUT", "repos/o/r/actions/permissions"),
                ("PATCH", "repos/o/r/actions/variables/LEVEL"),
            ],
        )

    def test_label_names_match_without_case(self) -> None:
        declaration = {"labels": [{"name": "Bug", "color": "#D73A4A"}]}
        cases = (
            ("d73a4a", []),
            ("000000", [("PATCH", "repos/o/r/labels/bug", {"color": "d73a4a"})]),
        )
        for color, writes in cases:
            with self.subTest(color):
                live = [{"name": "bug", "color": color, "description": ""}]
                self.assertEqual(
                    self._writes(declaration, **{"repos/o/r/labels": live}), writes
                )

    def test_permissions_put_keeps_undeclared_live_settings(self) -> None:
        path = "repos/o/r/actions/permissions"
        live = {
            "enabled": True,
            "allowed_actions": "all",
            "sha_pinning_required": True,
            "selected_actions_url": "u",
        }
        cases = (
            (
                {"allowed_actions": "selected"},
                {
                    "enabled": True,
                    "allowed_actions": "selected",
                    "sha_pinning_required": True,
                },
            ),
            ({"enabled": False}, {"enabled": False}),
        )
        for declared, body in cases:
            with self.subTest(declared):
                declaration = {"actions": {"permissions": declared}}
                self.assertEqual(
                    self._writes(declaration, **{path: live}), [("PUT", path, body)]
                )

    def test_unreadable_enabled_flag_is_a_live_error(self) -> None:
        declaration = {"actions": {"permissions": {"allowed_actions": "selected"}}}
        with self.assertRaisesRegex(LiveError, "actions.permissions.enabled"):
            self._plan(declaration, **{"repos/o/r/actions/permissions": None})

    def test_workflow_permissions_go_to_their_own_endpoint(self) -> None:
        declaration = {
            "actions": {"permissions": {"default_workflow_permissions": "read"}}
        }
        workflow = "repos/o/r/actions/permissions/workflow"
        approve = {"can_approve_pull_request_reviews": True}
        writes = self._writes(
            declaration,
            **{workflow: {"default_workflow_permissions": "write", **approve}},
        )
        self.assertEqual(
            writes,
            [("PUT", workflow, {"default_workflow_permissions": "read", **approve})],
        )

    def test_reviewer_login_is_resolved_to_its_id(self) -> None:
        declaration = {"environments": [{"name": "updater", "reviewers": ["kim"]}]}
        writes = self._writes(declaration, **{ENV: None, "users/kim": {"id": 9}})
        self.assertEqual(
            writes, [("PUT", ENV, {"reviewers": [{"type": "User", "id": 9}]})]
        )

    def test_added_reviewer_keeps_the_live_ones(self) -> None:
        declaration = {"environments": [{"name": "updater", "reviewers": ["kim"]}]}
        writes = self._writes(declaration, **{"users/kim": {"id": 9}})
        self.assertEqual(writes, [("PUT", ENV, {"reviewers": BOTH_REVIEWERS})])

    def test_environment_write_keeps_undeclared_live_rules(self) -> None:
        live = {
            "protection_rules": [
                {"type": "wait_timer", "wait_timer": 30},
                {
                    "type": "required_reviewers",
                    "prevent_self_review": True,
                    "reviewers": [
                        {"type": "User", "reviewer": {"id": 7, "login": "k"}}
                    ],
                },
            ],
            "deployment_branch_policy": {"protected_branches": True},
        }
        declaration = {"environments": [{"name": "updater", "reviewers": ["kim"]}]}
        writes = self._writes(declaration, **{ENV: live, "users/kim": {"id": 9}})
        self.assertEqual(
            writes,
            [
                (
                    "PUT",
                    ENV,
                    {
                        "reviewers": BOTH_REVIEWERS,
                        "wait_timer": 30,
                        "prevent_self_review": True,
                        "deployment_branch_policy": {"protected_branches": True},
                    },
                )
            ],
        )

    def test_protection_write_keeps_undeclared_live_settings(self) -> None:
        path = "repos/o/r/branches/main/protection"
        checks = [{"context": "merge-approved", "app_id": 77}]
        live = {
            "required_status_checks": {
                "strict": True,
                "contexts": ["merge-approved"],
                "checks": checks,
            },
            "enforce_admins": {"enabled": False},
            "required_conversation_resolution": {"enabled": True},
        }
        [(method, target, body)] = self._writes(
            {"branches": DECLARATION["branches"]}, **{path: live}
        )
        self.assertEqual((method, target), ("PUT", path))
        self.assertEqual(
            body["required_status_checks"], {"strict": True, "checks": checks}
        )
        self.assertIs(body["required_conversation_resolution"], True)
        self.assertIs(body["enforce_admins"], True)

    def test_partial_protection_stops_before_any_write(self) -> None:
        declaration = {
            "repository": {"allow_auto_merge": False},
            "branches": [{"name": "main", "protection": {"enforce_admins": False}}],
        }
        with self.assertRaisesRegex(LiveError, "required_status_checks"):
            self._plan(declaration)

    def test_one_unreadable_environment_leaves_the_others_planned(self) -> None:
        declaration = {
            "environments": [
                {
                    "name": "updater",
                    "wait_timer": 5,
                    "variables": [{"name": "V"}],
                },
                {"name": "other", "secrets": [NEW_SECRET]},
                {"name": "last"},
            ]
        }
        result = self._plan(
            declaration,
            **{
                f"{ENV}/variables": FORBIDDEN,
                "repos/o/r/environments/other": FORBIDDEN,
                "repos/o/r/environments/last": None,
            },
        )
        self.assertEqual(
            [(call.method, call.path) for call in result.calls],
            [("PUT", ENV), ("PUT", "repos/o/r/environments/last")],
        )
        self.assertEqual(
            result.holding,
            [
                "environments[updater].variables",
                "environments[other]",
                "environments[other].secrets",
            ],
        )

    def test_protection_follows_a_declared_default_branch_change(self) -> None:
        protection = DECLARATION["branches"][0]["protection"]
        declaration = {
            "repository": {"default_branch": "develop"},
            "branches": [{"default": True, "protection": protection}],
        }
        self.assertEqual(
            self._writes(declaration),
            [
                ("PATCH", "repos/o/r", {"default_branch": "develop"}),
                ("PUT", "repos/o/r/branches/develop/protection", protection),
            ],
        )

    def test_unknown_reviewer_raises(self) -> None:
        declaration = {"environments": [{"name": "updater", "reviewers": ["kim"]}]}
        with self.assertRaises(LiveError):
            self._plan(declaration, **{ENV: None})

    def test_unprotecting_a_branch_is_a_delete(self) -> None:
        declaration = {"branches": [{"name": "main", "protection": None}]}
        self.assertEqual(
            self._writes(declaration),
            [("DELETE", "repos/o/r/branches/main/protection", None)],
        )

    def test_variable_without_value_is_skipped_when_missing(self) -> None:
        declaration = {"variables": [{"name": "NEW"}]}
        result = self._plan(declaration)
        self.assertEqual(result.calls, [])
        self.assertTrue(result.skipped[0].startswith("variables[NEW]"))

    def test_unreadable_section_is_skipped_not_written(self) -> None:
        result = self._plan(
            {"labels": DECLARATION["labels"]}, **{"repos/o/r/labels": FORBIDDEN}
        )
        self.assertEqual(result.calls, [])
        self.assertTrue(result.skipped[0].startswith("labels"))


class TestGhWrite(unittest.TestCase):
    def test_body_reaches_gh_through_stdin_only(self) -> None:
        fake = FakeGh({}, GITHUB_ORIGIN, writable=True)
        with patch("subprocess.run", fake):
            gh_write("PATCH", "repos/o/r", {"description": "unique-body-value"})
        self.assertEqual(
            fake.writes, [("PATCH", "repos/o/r", {"description": "unique-body-value"})]
        )
        self.assertFalse(any("unique-body-value" in arg for arg in fake.calls[0]))

    def test_refused_write_raises_with_its_status(self) -> None:
        refused = Result([], 1, "", "Validation Failed (HTTP 422)")
        with (
            patch("subprocess.run", return_value=refused),
            self.assertRaisesRegex(LiveError, "HTTP 422"),
        ):
            gh_write("DELETE", "repos/o/r/branches/main/protection", None)


if __name__ == "__main__":
    unittest.main()
