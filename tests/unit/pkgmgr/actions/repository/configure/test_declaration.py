from __future__ import annotations

import tempfile
import textwrap
import unittest
from pathlib import Path

from pkgmgr.actions.repository.configure import (
    DECLARATION_PATH,
    DeclarationError,
    load,
    profile_names,
)


class TestDeclaration(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.repo = Path(self._tmp.name)

    def _load(self, text: str) -> dict:
        path = self.repo / DECLARATION_PATH
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(text), encoding="utf-8")
        return load(self.repo)

    def _refused(self, text: str, key_path: str) -> None:
        with self.assertRaises(DeclarationError) as caught:
            self._load(text)
        self.assertIn(key_path, str(caught.exception))

    def test_missing_file_is_not_configured(self) -> None:
        self.assertIsNone(load(self.repo))

    def test_every_shipped_profile_loads(self) -> None:
        for name in profile_names():
            with self.subTest(profile=name):
                self.assertTrue(self._load(f"extends: [{name}]\n"))

    def test_override_wins_key_by_key(self) -> None:
        merged = self._load(
            """
            extends: [automerge-ci]
            repository:
              allow_auto_merge: false
              has_wiki: false
            environments:
              - name: updater
                wait_timer: 5
            """
        )
        self.assertEqual(
            merged["repository"], {"allow_auto_merge": False, "has_wiki": False}
        )
        (updater,) = merged["environments"]
        self.assertEqual(updater["wait_timer"], 5)
        self.assertEqual(
            [secret["name"] for secret in updater["secrets"]],
            ["BOT_APP_CLIENT_ID", "BOT_APP_PRIVATE_KEY"],
        )
        self.assertNotIn("extends", merged)

    def test_later_profile_merges_into_the_same_default_branch(self) -> None:
        merged = self._load("extends: [automerge-ci, scorecard]\n")
        (branch,) = merged["branches"]
        protection = branch["protection"]
        self.assertEqual(
            protection["required_pull_request_reviews"],
            {"required_approving_review_count": 1},
        )
        self.assertFalse(protection["allow_force_pushes"])

    def test_empty_list_clears_the_profile_list(self) -> None:
        merged = self._load("extends: [automerge-ci]\napps: []\n")
        self.assertEqual(merged["apps"], [])

    def test_empty_file_is_an_empty_declaration(self) -> None:
        self.assertEqual(self._load(""), {})

    def test_invalid_declarations_name_the_key_path(self) -> None:
        cases = {
            "unknown top-level key": ("colour: red\n", "colour"),
            "wrong type": ("repository: [a]\n", "repository"),
            "unknown profile": ("extends: [nope]\n", "extends[0]"),
            "secret value": (
                "secrets:\n  - name: A\n    source: stdin\n    value: x\n",
                "secrets[0].value",
            ),
            "environment secret value": (
                (
                    "environments:\n  - name: e\n    secrets:\n"
                    "      - name: A\n        source: stdin\n        value: x\n"
                ),
                "environments[0].secrets[0].value",
            ),
            "unknown secret source": (
                "secrets:\n  - name: A\n    source: env\n",
                "secrets[0].source",
            ),
            "pass without entry": (
                "secrets:\n  - name: A\n    source: pass\n",
                "secrets[0].entry",
            ),
            "duplicate name": (
                "labels:\n  - name: bug\n  - name: bug\n",
                "labels[1]",
            ),
            "branch with name and default": (
                "branches:\n  - name: main\n    default: true\n",
                "branches[0]",
            ),
            "unknown item key": (
                "labels:\n  - name: a\n    size: 1\n",
                "labels[0].size",
            ),
            "secret source not a string": (
                "secrets:\n  - name: A\n    source: [stdin]\n",
                "secrets[0].source",
            ),
            "bool as int": (
                "environments:\n  - name: e\n    wait_timer: true\n",
                "environments[0].wait_timer",
            ),
            "not a mapping": ("- a\n", str(DECLARATION_PATH)),
        }
        for label, (text, key_path) in cases.items():
            with self.subTest(label):
                self._refused(text, key_path)


if __name__ == "__main__":
    unittest.main()
