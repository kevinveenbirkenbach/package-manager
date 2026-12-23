from __future__ import annotations

import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import yaml

from pkgmgr.actions.repository.guards.closed_main import refuse_closed_main

CHECKS = {"strict": True, "contexts": ["test"]}


def branches(which: dict, protection: dict) -> dict:
    rules = {
        "required_status_checks": None,
        "enforce_admins": True,
        "required_pull_request_reviews": None,
        "restrictions": None,
        **protection,
    }
    return {"branches": [{**which, "protection": rules}]}


class RefuseClosedMainTests(unittest.TestCase):
    def _refused(self, declared: dict) -> bool:
        return self._refused_by(yaml.safe_dump(declared))

    def _refused_by(self, text: str) -> bool:
        with tempfile.TemporaryDirectory() as root:
            declaration = Path(root, ".github", "repository.yml")
            declaration.parent.mkdir()
            declaration.write_text(text)
            with patch(
                "pkgmgr.actions.repository.guards.closed_main.get_repo_root",
                return_value=root,
            ):
                try:
                    refuse_closed_main("main", "Go another way.", ".")
                except RuntimeError as exc:
                    self.assertIn("Go another way.", str(exc))
                    return True
        return False

    def test_only_a_rule_that_holds_for_everybody_closes_main(self) -> None:
        def reviews(**rules: object) -> dict:
            return {"required_pull_request_reviews": rules}

        somebody = {"bypass_pull_request_allowances": {"users": ["maintainer"]}}
        nobody = {"bypass_pull_request_allowances": {"users": []}}
        for reason, protection, refused in (
            ("pull requests", reviews(), True),
            ("checks", {"required_status_checks": CHECKS}, True),
            ("nobody is exempt", reviews(**nobody), True),
            ("somebody is exempt", reviews(**somebody), False),
            (
                "exempt, but not from the checks",
                {**reviews(**somebody), "required_status_checks": CHECKS},
                True,
            ),
            ("admins may push", {**reviews(), "enforce_admins": False}, False),
            ("no such rule", {}, False),
        ):
            with self.subTest(reason=reason):
                declared = branches({"name": "main"}, protection)
                self.assertEqual(self._refused(declared), refused)

    def test_a_declaration_does_not_steer_the_terminal(self) -> None:
        with redirect_stdout(io.StringIO()) as out:
            refused = self._refused_by('"other\\e[2J": 1\n')

        self.assertFalse(refused)
        self.assertIn("other", out.getvalue())
        self.assertNotIn("\x1b", out.getvalue())

    def test_the_rule_of_the_default_branch_closes_only_that_one(self) -> None:
        for default, refused in (("main", True), ("develop", False)):
            with self.subTest(default=default):
                declared = {
                    "repository": {"default_branch": default},
                    **branches({"default": True}, {"required_status_checks": CHECKS}),
                }
                self.assertEqual(self._refused(declared), refused)


if __name__ == "__main__":
    unittest.main()
