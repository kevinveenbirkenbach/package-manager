from __future__ import annotations

import copy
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

    def test_matching_repository_has_no_drift(self) -> None:
        report, fake = self._check()
        self.assertEqual(report.drift, [])
        self.assertTrue(report.secrets_declared)
        self.assertTrue(all(call[2:4] == ["--method", "GET"] for call in fake.calls))

    def test_policies_without_api_are_unverified_not_drift(self) -> None:
        report, _ = self._check()
        self.assertEqual(len(report.unverified), 1)
        self.assertIn("actions.policies", report.unverified[0])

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
            "user/installations/5/repositories": (
                {"repositories": [{"id": 1}]},
                "apps[merge]",
            ),
        }
        for path, (body, key_path) in cases.items():
            with self.subTest(path):
                report, _ = self._check(**{path: body})
                self.assertEqual(len(report.drift), 1)
                self.assertTrue(report.drift[0].startswith(key_path))

    def test_missing_items_are_drift(self) -> None:
        routes = copy.deepcopy(ROUTES)
        del routes["repos/o/r/environments/updater"]
        del routes["repos/o/r/branches/main/protection"]
        fake = FakeGh(routes, GITHUB_ORIGIN)
        with patch("subprocess.run", fake):
            report = check(DECLARATION, SLUG)
        self.assertEqual(len(report.drift), 2)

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

    def test_unlisted_installations_leave_apps_unverified(self) -> None:
        report, _ = self._check(**{"user/installations": FORBIDDEN})
        self.assertEqual(report.drift, [])
        self.assertTrue(any(line.startswith("apps") for line in report.unverified))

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
