from __future__ import annotations

import unittest
from typing import Any

from pkgmgr.actions.repository.configure.protection import protection_body

LIVE: dict[str, Any] = {
    "url": "u",
    "required_status_checks": {
        "url": "u",
        "strict": False,
        "contexts": ["test", "merge-approved", "lint"],
        "contexts_url": "u",
        "checks": [
            {"context": "test", "app_id": 15368},
            {"context": "merge-approved", "app_id": 77},
            {"context": "lint", "app_id": None},
        ],
    },
    "enforce_admins": {"url": "u", "enabled": False},
    "required_pull_request_reviews": {
        "url": "u",
        "dismiss_stale_reviews": True,
        "require_code_owner_reviews": True,
        "required_approving_review_count": 2,
        "require_last_push_approval": True,
        "dismissal_restrictions": {
            "url": "u",
            "users": [{"login": "kim"}],
            "teams": [{"slug": "ops"}],
            "apps": [],
        },
    },
    "restrictions": {
        "url": "u",
        "users": [{"login": "kim"}],
        "teams": [],
        "apps": [{"slug": "merge"}],
    },
    "required_linear_history": {"enabled": True},
    "allow_deletions": {"enabled": False},
    "required_conversation_resolution": {"enabled": True},
    "required_signatures": {"url": "u", "enabled": True},
}


def _declared(**parts: Any) -> dict[str, Any]:
    return {
        "required_status_checks": None,
        "enforce_admins": True,
        "required_pull_request_reviews": None,
        "restrictions": None,
        **parts,
    }


class TestProtectionBody(unittest.TestCase):
    def test_undeclared_live_settings_are_kept(self) -> None:
        declared = _declared(
            required_status_checks={"strict": True, "contexts": []},
            required_pull_request_reviews={"required_approving_review_count": 1},
            restrictions={"users": ["lee"]},
        )
        self.assertEqual(
            protection_body(declared, LIVE),
            {
                "required_linear_history": True,
                "required_conversation_resolution": True,
                "enforce_admins": True,
                "required_status_checks": {
                    "strict": True,
                    "checks": [
                        {"context": "test", "app_id": 15368},
                        {"context": "merge-approved", "app_id": 77},
                        {"context": "lint", "app_id": -1},
                    ],
                },
                "required_pull_request_reviews": {
                    "dismiss_stale_reviews": True,
                    "require_code_owner_reviews": True,
                    "required_approving_review_count": 1,
                    "require_last_push_approval": True,
                    "dismissal_restrictions": {
                        "users": ["kim"],
                        "teams": ["ops"],
                        "apps": [],
                    },
                },
                "restrictions": {
                    "users": ["kim", "lee"],
                    "teams": [],
                    "apps": ["merge"],
                },
            },
        )

    def test_declared_values_win_over_live_ones(self) -> None:
        body = protection_body(_declared(required_linear_history=False), LIVE)
        self.assertIs(body["required_linear_history"], False)
        for part in (
            "required_status_checks",
            "required_pull_request_reviews",
            "restrictions",
        ):
            self.assertIsNone(body[part])

    def test_a_check_keeps_its_live_app_unless_the_declaration_names_one(self) -> None:
        cases = (
            ({"contexts": ["merge-approved"]}, 77),
            ({"checks": [{"context": "merge-approved"}]}, 77),
            ({"checks": [{"context": "merge-approved", "app_id": 5}]}, 5),
        )
        for checks, app in cases:
            with self.subTest(checks):
                declared = _declared(required_status_checks={"strict": True, **checks})
                body = protection_body(declared, LIVE)["required_status_checks"]
                self.assertEqual(len(body["checks"]), 3)
                self.assertIn(
                    {"context": "merge-approved", "app_id": app}, body["checks"]
                )

    def test_contexts_and_checks_never_go_together(self) -> None:
        cases = (
            ({"contexts": []}, {"contexts": []}),
            ({"contexts": ["a"]}, {"checks": [{"context": "a"}]}),
            (
                {"contexts": [], "checks": [{"context": "a", "app_id": 1}]},
                {"checks": [{"context": "a", "app_id": 1}]},
            ),
        )
        for checks, sent in cases:
            with self.subTest(checks):
                declared = _declared(required_status_checks={"strict": True, **checks})
                self.assertEqual(
                    protection_body(declared, {})["required_status_checks"],
                    {"strict": True, **sent},
                )

    def test_new_restrictions_name_users_and_teams(self) -> None:
        declared = _declared(restrictions={"users": ["lee"]})
        self.assertEqual(
            protection_body(declared, {})["restrictions"],
            {"users": ["lee"], "teams": []},
        )


if __name__ == "__main__":
    unittest.main()
