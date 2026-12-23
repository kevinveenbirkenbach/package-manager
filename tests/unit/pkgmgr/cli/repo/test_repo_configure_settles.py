from __future__ import annotations

import unittest
from typing import Any
from unittest.mock import patch

import yaml

from tests.unit.pkgmgr.actions.repository.configure.fake_gh import (
    FORBIDDEN,
    GITHUB_ORIGIN,
    FakeGh,
    SettlingGh,
)

from .configure_case import ConfigureCase

PROTECTION = "repos/o/r/branches/main/protection"
KIM = {"users": [{"login": "kim"}], "teams": [], "apps": []}
OPEN = {
    "required_status_checks": None,
    "enforce_admins": True,
    "required_pull_request_reviews": None,
    "restrictions": None,
}


def _protected(**parts: Any) -> str:
    item = {"default": True, "protection": {**OPEN, **parts}}
    return yaml.safe_dump({"branches": [item]})


def _reviews(**parts: Any) -> str:
    return _protected(required_pull_request_reviews=parts)


STRICTER = {
    "required_status_checks": {"strict": True, "contexts": ["test"]},
    "required_pull_request_reviews": {"required_approving_review_count": 2},
}


class TestApplySettles(ConfigureCase):
    def _github(self, protection: dict | None) -> SettlingGh:
        repo = {"id": 1, "default_branch": "main"}
        routes = {"repos/o/r": repo, PROTECTION: protection}
        return SettlingGh(routes, GITHUB_ORIGIN)

    def _configure(self, github: FakeGh, mode: str) -> tuple[int, str]:
        with patch("subprocess.run", github):
            code, out, err = self._run("repo", "configure", str(self.repo), mode)
        return code, out + err

    def _settle(self, text: str, protection: dict | None) -> dict:
        self._declare(text)
        github = self._github(protection)
        self.assertEqual(self._configure(github, "--apply")[0], 0)
        first = len(github.writes)
        self.assertEqual(self._configure(github, "--apply")[0], 0)
        self.assertEqual(github.writes[first:], [])
        self.assertEqual(self._configure(github, "--check")[0], 0)
        return github.routes[PROTECTION]

    def test_what_github_answers_in_other_words_is_no_drift(self) -> None:
        any_app = {"strict": True, "checks": [{"context": "lint", "app_id": -1}]}
        cases = {
            "toggles as null": _protected(enforce_admins=None, allow_force_pushes=None),
            "dismissal for everyone": _reviews(dismissal_restrictions={}),
            "bypass for nobody": _reviews(bypass_pull_request_allowances={}),
            "bypass names nobody": _reviews(
                bypass_pull_request_allowances={"users": []}
            ),
            "a check any App may set": _protected(required_status_checks=any_app),
            "a login in other case": _protected(restrictions={"users": ["Kim"]}),
        }
        for label, text in cases.items():
            with self.subTest(label):
                self._settle(text, None)

    def test_the_branch_by_name_beats_the_profile_for_good(self) -> None:
        for protection in ({**OPEN, **STRICTER}, STRICTER):
            with self.subTest(sorted(protection)):
                item = {"name": "main", "protection": protection}
                declaration = {"extends": ["scorecard"], "branches": [item]}
                live = self._settle(yaml.safe_dump(declaration), None)
                reviews = live["required_pull_request_reviews"]
                self.assertEqual(reviews["required_approving_review_count"], 2)
                self.assertEqual(live["required_status_checks"]["contexts"], ["test"])
                self.assertTrue(live["enforce_admins"]["enabled"])

    def test_an_empty_mapping_switches_the_live_list_off(self) -> None:
        for key in ("dismissal_restrictions", "bypass_pull_request_allowances"):
            for declared, left in (({}, None), ({"users": []}, KIM)):
                with self.subTest(key, declared=declared):
                    rules = {"required_approving_review_count": 1, key: KIM}
                    live = {
                        "enforce_admins": {"enabled": False},
                        "required_pull_request_reviews": rules,
                    }
                    settled = self._settle(_reviews(**{key: declared}), live)
                    reviews = settled["required_pull_request_reviews"]
                    self.assertEqual(reviews.get(key), left)


class TestReport(ConfigureCase):
    def _report(self, routes: dict[str, Any], *argv: str) -> tuple[int, str]:
        repo = {"id": 1, "default_branch": "main"}
        github = FakeGh({"repos/o/r": repo, **routes}, GITHUB_ORIGIN, writable=True)
        with patch("subprocess.run", github):
            code, out, err = self._run("repo", "configure", *argv)
        return code, out + err

    def test_a_path_that_is_no_directory_is_never_not_configured(self) -> None:
        for mode in ("--check", "--dry-run", "--apply"):
            with self.subTest(mode):
                code, text = self._report({}, str(self.repo / "clnoe"), mode)
                self.assertEqual(code, 2)
                self.assertIn("clnoe: no such directory", text)

    def test_an_app_this_token_cannot_look_up_is_named_with_its_page(self) -> None:
        self._declare("apps:\n  - name: merge\n")
        hidden = {"user/installations": FORBIDDEN}
        code, text = self._report(hidden, str(self.repo), "--apply")
        self.assertEqual(code, 0)
        self.assertIn("https://github.com/apps/merge/installations/new", text)
        code, text = self._report(hidden, str(self.repo), "--check")
        self.assertEqual(code, 0)
        self.assertIn("[check by hand] apps[merge]", text.splitlines())

    def test_a_declared_name_cannot_forge_a_line_of_the_report(self) -> None:
        forged = "[repo configure] o/r: 0 drift, 0 unverified"
        name = f"x\x1b[1A\x1b[2K\n{forged}\n\x1b[8m\u2028\u202e"
        item = {"name": name, "protection": OPEN}
        self._declare(yaml.safe_dump({"branches": [item]}))
        for mode in ("--check", "--dry-run", "--apply"):
            with self.subTest(mode):
                _, text = self._report({}, str(self.repo), mode)
                self.assertNotIn(forged, text.splitlines())
                self.assertTrue(text.replace("\n", "").isprintable())


if __name__ == "__main__":
    unittest.main()
