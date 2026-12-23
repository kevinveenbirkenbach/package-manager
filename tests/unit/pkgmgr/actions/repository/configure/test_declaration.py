from __future__ import annotations

import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest.mock import patch

from pkgmgr.actions.repository.configure import (
    DECLARATION_PATH,
    DeclarationError,
    load,
    profile_names,
)
from pkgmgr.actions.repository.configure.merge import named_branches

_PROTECTION = "branches:\n  - default: true\n    protection:\n"
_INVALID = {
    "unknown top-level key": ("colour: red\n", "colour"),
    "wrong type": ("repository: [a]\n", "repository"),
    "wrong nested type": ("actions:\n  permissions: true\n", "actions.permissions"),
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
    "secret file path relative to the working directory": (
        "secrets:\n  - name: KEY\n    source: file\n    path: keys/app.pem\n",
        "secrets[0].path",
    ),
    "app name with a terminal escape": (
        'apps:\n  - name: "merge\\e[2J"\n',
        "apps[0].name",
    ),
    "actions key with a forged line": (
        'actions:\n  "policies\\nok": {}\n',
        "actions.'policies\\nok'",
    ),
    "secret name read as a gh flag": (
        "secrets:\n  - name: --env-file=/home/u/.env\n    source: stdin\n",
        "secrets[0].name",
    ),
    "secret name with a non-ASCII letter": (
        "secrets:\n  - name: ſECRET\n    source: stdin\n",
        "secrets[0].name",
    ),
    "environment names differing only in case": (
        "environments:\n  - name: prod\n  - name: Prod\n",
        "environments[Prod]",
    ),
    "secret name GitHub reserves": (
        "secrets:\n  - name: github_pat\n    source: stdin\n",
        "secrets[0].name",
    ),
    "multiline outside pass": (
        "secrets:\n  - name: A\n    source: stdin\n    multiline: true\n",
        "secrets[0].multiline",
    ),
    "multiline not a bool": (
        "secrets:\n  - name: A\n    source: pass\n    entry: e\n    multiline: maybe\n",
        "secrets[0].multiline",
    ),
    "duplicate name": ("labels:\n  - name: bug\n  - name: bug\n", "labels[1]"),
    "branch with name and default": (
        "branches:\n  - name: main\n    default: true\n",
        "branches[0]",
    ),
    "unknown item key": ("labels:\n  - name: a\n    size: 1\n", "labels[0].size"),
    "secret source not a string": (
        "secrets:\n  - name: A\n    source: [stdin]\n",
        "secrets[0].source",
    ),
    "bool as int": (
        "environments:\n  - name: e\n    wait_timer: true\n",
        "environments[0].wait_timer",
    ),
    "not a mapping": ("- a\n", str(DECLARATION_PATH)),
    "duplicate yaml key": (
        "repository: {}\nrepository: {}\n",
        "duplicate key 'repository'",
    ),
    "duplicate yaml key, other spelling": (
        "repository:\n  true: 1\n  yes: 2\n",
        "duplicate key 'yes'",
    ),
    "duplicate default branch": (
        "branches:\n  - default: true\n  - default: true\n",
        "branches[1]",
    ),
    "default branch not a string": (
        "repository:\n  default_branch: 2024\n",
        "repository.default_branch: must be a str",
    ),
    "topic in a spelling GitHub does not keep": (
        "repository:\n  topics: [cli, Python]\n",
        "repository.topics[1]: only a-z",
    ),
    "topics not a list": (
        "repository:\n  topics: python\n",
        "repository.topics: must be a list",
    ),
    "reviewer neither a name nor a mapping": (
        "environments:\n  - name: e\n    reviewers: [kim, 7]\n",
        "environments[0].reviewers[1]: must be a str or dict",
    ),
    "archived not a bool": (
        'repository:\n  archived: "true"\n',
        "repository.archived: must be a bool",
    ),
    "protection neither dict nor null": (
        "branches:\n  - default: true\n    protection: yes\n",
        "branches[0].protection: must be a dict or null",
    ),
    "unknown protection key": (
        _PROTECTION + "      required_conversations: true\n",
        "branches[0].protection.required_conversations: unknown key",
    ),
    "protection toggle null": (
        _PROTECTION + "      lock_branch: null\n",
        "branches[0].protection.lock_branch: must be a bool",
    ),
    "required checks not a list": (
        _PROTECTION + "      required_status_checks:\n        contexts: null\n",
        "branches[0].protection.required_status_checks.contexts: must be a list",
    ),
    "restricted user not a string": (
        _PROTECTION + "      restrictions:\n        users: [7]\n",
        "branches[0].protection.restrictions.users[0]: must be a str",
    ),
    "required check without a context": (
        _PROTECTION + "      required_status_checks:\n        checks: [{app_id: 1}]\n",
        "branches[0].protection.required_status_checks.checks[0].context: required",
    ),
    "required checks without strict": (
        _PROTECTION + "      required_status_checks:\n        contexts: [a]\n",
        "protection.required_status_checks.strict: required",
    ),
}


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

    def test_a_directory_that_does_not_exist_is_refused(self) -> None:
        with self.assertRaisesRegex(DeclarationError, "no such directory"):
            load(self.repo / "clnoe")

    def test_an_item_by_name_wins_over_the_default_marker(self) -> None:
        marked = {"default": True, "protection": {"x": 1, "y": 1}}
        by_name = {"name": "main", "protection": {"y": 2}}
        other = {"name": "next", "default": False}
        for declared in ([marked, by_name, other], [by_name, marked, other]):
            with self.subTest(first=declared[0]):
                self.assertEqual(
                    named_branches(declared, "main"),
                    [
                        {"name": "main", "protection": {"x": 1, "y": 2}},
                        {"name": "next"},
                    ],
                )
        self.assertEqual(
            named_branches([marked, by_name], "develop"),
            [{"name": "develop", "protection": marked["protection"]}, by_name],
        )

    def test_every_shipped_profile_loads(self) -> None:
        for name in profile_names():
            with self.subTest(profile=name):
                self.assertTrue(self._load(f"extends: [{name}]\n"))

    def test_no_shipped_profile_asks_for_an_app_of_its_own_choice(self) -> None:
        for name in profile_names():
            with self.subTest(profile=name):
                self.assertFalse(self._load(f"extends: [{name}]\n").get("apps"))
                own = self._load(f"extends: [{name}]\napps:\n  - name: my-merger\n")
                self.assertEqual(own["apps"], [{"name": "my-merger"}])

    def _with_profiles(self, text: str, profiles: dict[str, dict]) -> dict:
        with patch(
            "pkgmgr.actions.repository.configure.declaration._profile",
            side_effect=lambda name, _where: profiles[name],
        ):
            return self._load(text)

    def test_override_wins_key_by_key(self) -> None:
        base = {
            "repository": {"a": 1, "b": 2},
            "environments": [
                {"name": "env", "secrets": [{"name": "S", "source": "stdin"}]}
            ],
        }
        merged = self._with_profiles(
            """
            extends: [base]
            repository:
              b: 3
            environments:
              - name: env
                wait_timer: 5
            """,
            {"base": base},
        )
        self.assertEqual(merged["repository"], {"a": 1, "b": 3})
        self.assertEqual(
            merged["environments"],
            [
                {
                    "name": "env",
                    "secrets": [{"name": "S", "source": "stdin"}],
                    "wait_timer": 5,
                }
            ],
        )
        self.assertNotIn("extends", merged)

    def test_override_with_another_source_replaces_the_secret(self) -> None:
        base = {
            "environments": [
                {
                    "name": "env",
                    "secrets": [
                        {"name": "S", "source": "pass", "entry": "e", "multiline": True}
                    ],
                }
            ]
        }
        text = (
            "extends: [base]\nenvironments:\n  - name: env\n"
            "    secrets:\n      - name: S\n        source: stdin\n"
        )
        merged = self._with_profiles(text, {"base": base})
        self.assertEqual(
            merged["environments"][0]["secrets"], [{"name": "S", "source": "stdin"}]
        )

    def test_names_differing_only_in_case_are_refused(self) -> None:
        cases = {
            "secrets": (
                {"secrets": [{"name": "BOT_ID", "source": "prompt"}]},
                "secrets:\n  - name: bot_id\n    source: stdin\n",
            ),
            "variables": (
                {"variables": [{"name": "LEVEL", "value": "1"}]},
                "variables:\n  - name: level\n    value: '2'\n",
            ),
            "labels": (
                {"labels": [{"name": "Bug"}]},
                "labels:\n  - name: bug\n",
            ),
        }
        for kind, (base, text) in cases.items():
            with self.subTest(kind):
                with self.assertRaises(DeclarationError) as caught:
                    self._with_profiles(f"extends: [base]\n{text}", {"base": base})
                self.assertIn(kind, str(caught.exception))

    def test_later_profile_merges_into_the_same_default_branch(self) -> None:
        first = {"branches": [{"default": True, "protection": {"x": 1, "y": 1}}]}
        second = {"branches": [{"default": True, "protection": {"y": 2}}]}
        merged = self._with_profiles(
            "extends: [first, second]\n", {"first": first, "second": second}
        )
        self.assertEqual(
            merged["branches"], [{"default": True, "protection": {"x": 1, "y": 2}}]
        )

    def test_empty_list_clears_the_profile_list(self) -> None:
        merged = self._with_profiles(
            "extends: [base]\napps: []\n", {"base": {"apps": [{"name": "a"}]}}
        )
        self.assertEqual(merged["apps"], [])

    def test_list_without_names_is_replaced(self) -> None:
        base = {"environments": [{"name": "e", "reviewers": [{"id": 1}]}]}
        merged = self._with_profiles(
            "extends: [base]\nenvironments:\n  - name: e\n    reviewers: [{id: 2}]\n",
            {"base": base},
        )
        self.assertEqual(merged["environments"][0]["reviewers"], [{"id": 2}])

    def test_branch_named_like_the_default_marker_stays_separate(self) -> None:
        merged = self._load("branches:\n  - default: true\n  - name: '@default'\n")
        self.assertEqual(len(merged["branches"]), 2)

    def test_merge_key_overrides_its_anchor(self) -> None:
        merged = self._load(
            "labels:\n  - &bug {name: bug, color: red}\n  - {<<: *bug, name: crash}\n"
        )
        self.assertEqual(merged["labels"][1], {"name": "crash", "color": "red"})

    def test_yaml_error_names_the_position_without_the_source_line(self) -> None:
        with self.assertRaises(DeclarationError) as caught:
            self._load("repository:\n  token: s3cr3t: broken\n")
        self.assertIn("line 2", str(caught.exception))
        self.assertNotIn("s3cr3t", str(caught.exception))

    def test_non_utf8_file_is_refused(self) -> None:
        path = self.repo / DECLARATION_PATH
        path.parent.mkdir(parents=True)
        path.write_bytes(b"repository: \xff\n")
        with self.assertRaises(DeclarationError):
            load(self.repo)

    def test_unreadable_declaration_path_is_refused(self) -> None:
        denied = PermissionError(13, "Permission denied")
        with (
            patch("pathlib.Path.read_text", side_effect=denied),
            self.assertRaises(DeclarationError) as caught,
        ):
            load(self.repo)
        self.assertIn("Permission denied", str(caught.exception))

    def test_null_protection_loads_as_an_unprotected_branch(self) -> None:
        loaded = self._load("branches:\n  - default: true\n    protection: null\n")
        self.assertIsNone(loaded["branches"][0]["protection"])

    def test_empty_file_is_an_empty_declaration(self) -> None:
        self.assertEqual(self._load(""), {})

    def test_invalid_declarations_name_the_key_path(self) -> None:
        for label, (text, key_path) in _INVALID.items():
            with self.subTest(label):
                self._refused(text, key_path)


if __name__ == "__main__":
    unittest.main()
