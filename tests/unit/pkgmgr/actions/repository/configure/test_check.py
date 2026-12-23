from __future__ import annotations

import copy
import datetime
import unittest
from typing import Any
from unittest.mock import patch

from pkgmgr.actions.repository.configure.check import Report, check
from pkgmgr.actions.repository.configure.live import LiveError

from .fake_gh import FORBIDDEN, GITHUB_ORIGIN, FakeGh

SLUG = "o/r"

DECLARATION: dict[str, Any] = {
    "repository": {"allow_auto_merge": True},
    "branches": [
        {
            "default": True,
            "protection": {
                "required_status_checks": {"strict": True, "contexts": []},
                "enforce_admins": True,
                "required_pull_request_reviews": None,
                "restrictions": None,
            },
        }
    ],
    "environments": [
        {
            "name": "updater",
            "wait_timer": 0,
            "reviewers": [{"type": "User", "id": 7}],
            "secrets": [{"name": "app_key", "source": "file"}],
            "variables": [{"name": "MODE", "value": "auto"}],
        }
    ],
    "labels": [{"name": "bug", "color": "#D73A4A", "description": "Broken"}],
    "actions": {"permissions": {"enabled": True}, "policies": {"x": 1}},
    "secrets": [{"name": "TOKEN", "source": "prompt"}],
    "variables": [{"name": "LEVEL", "value": "3"}],
    "apps": [{"name": "merge"}],
}

ROUTES: dict[str, Any] = {
    "repos/o/r": {"id": 42, "default_branch": "main", "allow_auto_merge": True},
    "repos/o/r/branches/main/protection": {
        "url": "https://api.github.com/x",
        "required_status_checks": {"strict": True, "contexts": [], "url": "u"},
        "enforce_admins": {"url": "u", "enabled": True},
    },
    "repos/o/r/environments/updater": {
        "protection_rules": [
            {
                "type": "required_reviewers",
                "reviewers": [{"type": "User", "reviewer": {"id": 7, "login": "k"}}],
            }
        ]
    },
    "repos/o/r/environments/updater/secrets": {"secrets": [{"name": "APP_KEY"}]},
    "repos/o/r/environments/updater/variables": {
        "variables": [{"name": "MODE", "value": "auto"}]
    },
    "repos/o/r/labels": [
        {"name": "bug", "color": "d73a4a", "description": "Broken"},
        {"name": "wontfix", "color": "ffffff", "description": ""},
    ],
    "repos/o/r/actions/permissions": {"enabled": True, "allowed_actions": "all"},
    "repos/o/r/actions/secrets": {"secrets": [{"name": "TOKEN"}]},
    "repos/o/r/actions/variables": {"variables": [{"name": "LEVEL", "value": "3"}]},
    "user/installations": {"installations": [{"app_slug": "merge", "id": 5}]},
    "user/installations/5/repositories": {"repositories": [{"id": 42}]},
}


class TestCheck(unittest.TestCase):
    def _check(self, **changes: Any) -> tuple[Report, FakeGh]:
        routes = copy.deepcopy(ROUTES)
        routes.update(changes)
        fake = FakeGh(routes, GITHUB_ORIGIN)
        with patch("subprocess.run", fake):
            return check(DECLARATION, SLUG), fake

    def _check_only(self, declaration: dict[str, Any], **changes: Any) -> Report:
        routes = copy.deepcopy(ROUTES)
        routes.update(changes)
        with patch("subprocess.run", FakeGh(routes, GITHUB_ORIGIN)):
            return check(declaration, SLUG)

    def test_matching_repository_has_no_drift(self) -> None:
        report, _ = self._check()
        self.assertEqual(report.drift, [])
        self.assertTrue(report.names_only)

    def test_policies_without_api_are_a_guided_step_not_drift(self) -> None:
        report, _ = self._check()
        self.assertEqual([str(step) for step in report.guided], ["actions.policies"])
        self.assertEqual(report.unverified, [])
        self.assertEqual(report.drift, [])

    def test_each_mismatch_is_one_drift_line_naming_its_key_path(self) -> None:
        cases = {
            "repos/o/r/labels": (
                [{"name": "bug", "color": "000000", "description": "Broken"}],
                "labels[bug].color",
            ),
            "repos/o/r/actions/secrets": ({"secrets": []}, "secrets[TOKEN]"),
            "repos/o/r/environments/updater/variables": (
                {"variables": [{"name": "MODE", "value": "manual"}]},
                "environments[updater].variables[MODE]",
            ),
            "repos/o/r/branches/main/protection": (
                {
                    "required_status_checks": {"strict": True, "contexts": []},
                    "enforce_admins": {"enabled": False},
                },
                "branches[main].protection.enforce_admins",
            ),
        }
        for path, (body, key_path) in cases.items():
            with self.subTest(path):
                report, _ = self._check(**{path: body})
                self.assertEqual(len(report.drift), 1)
                self.assertTrue(report.drift[0].startswith(key_path))

    def test_missing_items_are_drift(self) -> None:
        routes = copy.deepcopy(ROUTES)
        for path in [path for path in routes if "environments/updater" in path]:
            del routes[path]
        del routes["repos/o/r/branches/main/protection"]
        fake = FakeGh(routes, GITHUB_ORIGIN)
        with patch("subprocess.run", fake):
            report = check(DECLARATION, SLUG)
        self.assertEqual(len(report.drift), 2)
        self.assertFalse(any("updater/secrets" in call[6] for call in fake.calls))

    def test_list_settings_are_a_declared_subset(self) -> None:
        declaration = {
            "repository": {"topics": ["python"]},
            "branches": [
                {"name": "main", "protection": {"restrictions": {"users": ["kim"]}}}
            ],
        }
        routes = {
            "repos/o/r": {**ROUTES["repos/o/r"], "topics": ["linux", "python"]},
            "repos/o/r/branches/main/protection": {
                "restrictions": {"users": [{"login": "kim", "url": "u"}], "url": "u"}
            },
        }
        self.assertEqual(self._check_only(declaration, **routes).drift, [])
        routes["repos/o/r"]["topics"] = ["linux"]
        drift = self._check_only(declaration, **routes).drift
        self.assertEqual(len(drift), 1)
        self.assertTrue(drift[0].startswith("repository.topics"))

    def test_declared_actor_mapping_checks_every_key(self) -> None:
        cases = {
            "other value": {"login": "kim", "type": "Bot"},
            "null for an absent key": {"login": "kim", "name": None},
        }
        protection = {"restrictions": {"users": [{"login": "kim", "type": "User"}]}}
        for label, user in cases.items():
            with self.subTest(label):
                declaration = {
                    "branches": [
                        {
                            "name": "main",
                            "protection": {"restrictions": {"users": [user]}},
                        }
                    ]
                }
                drift = self._check_only(
                    declaration, **{"repos/o/r/branches/main/protection": protection}
                ).drift
                self.assertEqual(len(drift), 1)
                self.assertTrue(
                    drift[0].startswith("branches[main].protection.restrictions")
                )

    def test_missing_gh_is_a_live_error(self) -> None:
        missing = FileNotFoundError(2, "No such file or directory")
        with (
            patch("subprocess.run", side_effect=missing),
            self.assertRaises(LiveError),
        ):
            check(DECLARATION, SLUG)

    def test_hidden_security_settings_are_unverified(self) -> None:
        report = self._check_only({"security": {"x": 1}})
        self.assertEqual(report.drift, [])
        self.assertTrue(report.unverified[0].startswith("security"))

    def test_workflow_permissions_come_from_their_own_endpoint(self) -> None:
        declaration = {
            "actions": {
                "permissions": {"enabled": True, "default_workflow_permissions": "read"}
            }
        }
        workflow = "repos/o/r/actions/permissions/workflow"
        cases = (
            ({"default_workflow_permissions": "read"}, [], []),
            ({"default_workflow_permissions": "write"}, ["actions.permissions"], []),
            (FORBIDDEN, [], ["actions.permissions.workflow"]),
        )
        for body, drift, unverified in cases:
            with self.subTest(body=body):
                report = self._check_only(declaration, **{workflow: body})
                self.assertEqual(
                    [line.split(".default")[0] for line in report.drift], drift
                )
                self.assertEqual(
                    [line.split(":")[0] for line in report.unverified], unverified
                )

    def test_any_installation_of_the_app_may_reach_the_repository(self) -> None:
        report = self._check_only(
            {"apps": [{"name": "merge"}]},
            **{
                "user/installations": {
                    "installations": [
                        {"app_slug": "merge", "id": 5},
                        {"app_slug": "merge", "id": 6},
                    ]
                },
                "user/installations/5/repositories": {"repositories": [{"id": 1}]},
                "user/installations/6/repositories": {"repositories": [{"id": 42}]},
            },
        )
        self.assertEqual(report.drift, [])
        self.assertEqual(report.unverified, [])

    def test_app_without_access_is_a_guided_step_not_drift(self) -> None:
        report = self._check_only(
            {"apps": [{"name": "merge"}]},
            **{"user/installations": {"installations": []}},
        )
        self.assertEqual(report.drift, [])
        self.assertEqual([str(step) for step in report.guided], ["apps[merge]"])

    def test_forbidden_permissions_still_read_the_workflow_endpoint(self) -> None:
        declaration = {
            "actions": {
                "permissions": {"enabled": True, "default_workflow_permissions": "read"}
            }
        }
        cases = (
            ("read", []),
            ("write", ["actions.permissions.default_workflow_permissions"]),
        )
        for value, drift in cases:
            with self.subTest(value):
                report = self._check_only(
                    declaration,
                    **{
                        "repos/o/r/actions/permissions": FORBIDDEN,
                        "repos/o/r/actions/permissions/workflow": {
                            "default_workflow_permissions": value
                        },
                    },
                )
                self.assertEqual([line.split(":")[0] for line in report.drift], drift)
                self.assertEqual(
                    [line.split(":")[0] for line in report.unverified],
                    ["actions.permissions.enabled"],
                )

    def test_scalar_reviewer_matches_by_login(self) -> None:
        cases = (
            ("k", []),
            ("K", []),
            ("nobody", ["environments[updater].reviewers"]),
        )
        for reviewer, drift in cases:
            with self.subTest(reviewer):
                declaration = {
                    "environments": [{"name": "updater", "reviewers": [reviewer]}]
                }
                report = self._check_only(declaration)
                self.assertEqual([line.split(":")[0] for line in report.drift], drift)

    def test_reviewer_drift_names_the_reviewer_as_declared(self) -> None:
        declaration = {"environments": [{"name": "updater", "reviewers": ["Nobody"]}]}
        report = self._check_only(declaration)
        self.assertIn("Nobody", report.drift[0])

    def test_reviewer_missing_from_environment_is_drift(self) -> None:
        report, _ = self._check(**{"repos/o/r/environments/updater": {}})
        self.assertEqual(len(report.drift), 1)
        self.assertTrue(report.drift[0].startswith("environments[updater].reviewers"))

    def test_forbidden_section_is_unverified(self) -> None:
        report, _ = self._check(**{"repos/o/r/branches/main/protection": FORBIDDEN})
        self.assertEqual(report.drift, [])
        self.assertTrue(any(line.startswith("branches") for line in report.unverified))

    def test_repository_field_hidden_from_the_token_is_unverified(self) -> None:
        report, _ = self._check(**{"repos/o/r": {"id": 42, "default_branch": "main"}})
        self.assertEqual(report.drift, [])
        self.assertIn("repository.allow_auto_merge", report.unverified[0])

    def test_forbidden_environment_secrets_keep_the_rest_checked(self) -> None:
        report, _ = self._check(
            **{
                "repos/o/r/environments/updater/secrets": FORBIDDEN,
                "repos/o/r/environments/updater": {},
            }
        )
        self.assertEqual(len(report.drift), 1)
        self.assertTrue(report.drift[0].startswith("environments[updater].reviewers"))
        self.assertTrue(
            any(
                line.startswith("environments[updater].secrets")
                for line in report.unverified
            )
        )

    def test_unlisted_installations_leave_each_app_to_check_by_hand(self) -> None:
        apps = {"apps": [{"name": "merge"}, {"name": "renovate"}]}
        report = self._check_only(apps, **{"user/installations": FORBIDDEN})
        self.assertEqual(report.drift, [])
        self.assertEqual([line.split(":")[0] for line in report.unverified], ["apps"])
        self.assertEqual(
            [(str(step), step.verifiable) for step in report.guided],
            [("apps[merge]", False), ("apps[renovate]", False)],
        )

    def test_team_reviewer_matches_whatever_type_the_team_itself_has(self) -> None:
        team = {"id": 3, "slug": "ops", "name": "Ops", "type": "organization"}
        rule = {
            "type": "required_reviewers",
            "reviewers": [{"type": "Team", "reviewer": team}],
        }
        reviewers = [{"type": "Team", "slug": "Ops"}]
        report = self._check_only(
            {"environments": [{"name": "updater", "reviewers": reviewers}]},
            **{"repos/o/r/environments/updater": {"protection_rules": [rule]}},
        )
        self.assertEqual(report.drift, [])

    def test_unreadable_installation_repositories_leave_the_app_unverified(
        self,
    ) -> None:
        report = self._check_only(
            {"apps": [{"name": "merge"}]},
            **{"user/installations/5/repositories": FORBIDDEN},
        )
        self.assertEqual(
            [(str(step), step.verifiable) for step in report.guided],
            [("apps[merge]", False)],
        )
        self.assertEqual(
            [line.split(":")[0] for line in report.unverified], ["apps[merge]"]
        )

    def test_policy_values_yaml_can_hold_still_form_a_step(self) -> None:
        report = self._check_only(
            {"actions": {"policies": {"since": datetime.date(2026, 1, 2)}}}
        )
        self.assertIn("2026-01-02", report.guided[0].detail)

    def test_drift_lines_carry_no_api_url(self) -> None:
        declaration = {"branches": [{"name": "main", "protection": None}]}
        fake = FakeGh(copy.deepcopy(ROUTES), GITHUB_ORIGIN)
        with patch("subprocess.run", fake):
            report = check(declaration, SLUG)
        self.assertEqual(len(report.drift), 1)
        self.assertNotIn("https://", report.drift[0])

    def test_unknown_repository_raises(self) -> None:
        with (
            patch("subprocess.run", FakeGh({}, GITHUB_ORIGIN)),
            self.assertRaises(LiveError),
        ):
            check(DECLARATION, SLUG)


if __name__ == "__main__":
    unittest.main()
