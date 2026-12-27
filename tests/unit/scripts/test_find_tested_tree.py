from __future__ import annotations

import json
import os
import subprocess
import unittest
from pathlib import Path

from tests.support.git_sandbox import git, isolated_root, origin_and_repo
from tests.support.programs import needs_programs

SCRIPTS = Path(__file__).resolve().parents[3] / "scripts" / "github"
FIND = SCRIPTS / "ci" / "find-tested-tree.sh"
WAIT = SCRIPTS / "mark-stable" / "wait-for-main-ci-success.sh"
GH = """#!/bin/sh
answer="$ANSWERS/${2##*[=/]}"
[ -e "$answer" ] || { echo '{"artifacts": []}' | jq -r "$4"; exit; }
jq -r "$4" "$answer"
"""
CI = {"path": ".github/workflows/ci.yml", "event": "pull_request"}
RED_ON_MAIN = """#!/bin/sh
echo '{"workflow_runs": [
  {"head_branch": "main", "status": "completed", "conclusion": "failure"}]}'
"""


@needs_programs("jq")
class FindTestedTreeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = isolated_root(self, {})
        _, self.repo = origin_and_repo(self.root)
        self.tree = git(self.repo, "rev-parse", "HEAD^{tree}")
        self.programs = Path(self.root, "bin")
        self.programs.mkdir()
        self._install("gh", GH)

    def _install(self, name: str, script: str) -> None:
        program = self.programs / name
        program.write_text(script, encoding="utf-8")
        program.chmod(0o700)

    def _answer(self, name: str, answer: dict) -> None:
        Path(self.root, name).write_text(json.dumps(answer), encoding="utf-8")

    def _remember(
        self,
        runs: dict[int, str | None],
        *,
        fork: bool = False,
        expired: bool = False,
        **source: str,
    ) -> None:
        """
        Args:
            runs: the runs that remembered the tree of HEAD, with their results.
            fork: whether they belong to a fork.
            expired: whether the server has dropped what they remembered.
            source: what is not like CI in these runs.
        """
        repository = {"repository_id": 1, "head_repository_id": 2 if fork else 1}
        found = [
            {"expired": expired, "workflow_run": {"id": run, **repository}}
            for run in runs
        ]
        self._answer(f"tested-{self.tree}", {"artifacts": found})
        for run, conclusion in runs.items():
            self._answer(str(run), {"conclusion": conclusion, **CI, **source})

    def _run(self, script: Path) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["bash", str(script)],
            cwd=self.repo,
            env={
                **os.environ,
                "PATH": f"{self.programs}{os.pathsep}{os.environ['PATH']}",
                "ANSWERS": self.root,
                "GH_TOKEN": "invented",
                "GITHUB_OUTPUT": os.path.join(self.root, "output"),
                "GITHUB_REF_NAME": "v1.0.0",
                "GITHUB_REPOSITORY": "acme/proj",
                "GITHUB_RUN_ID": "8",
                "GITHUB_SHA": git(self.repo, "rev-parse", "HEAD"),
            },
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )

    def _found(self) -> str:
        output = Path(self.root, "output")
        output.write_text("", encoding="utf-8")
        result = self._run(FIND)
        self.assertEqual(result.returncode, 0, result.stderr)
        return output.read_text(encoding="utf-8")

    def test_the_tree_of_a_green_pull_request_is_found(self) -> None:
        self._remember({7: "success"})

        self.assertEqual(self._found(), f"tree={self.tree}\n")

    def test_a_run_that_somebody_started_by_hand_is_a_proof(self) -> None:
        self._remember({7: "success"}, event="workflow_dispatch")

        self.assertEqual(self._found(), f"tree={self.tree}\n")

    def test_a_changed_file_needs_all_tests(self) -> None:
        self._remember({7: "success"})
        Path(self.repo, "new.txt").write_text("new", encoding="utf-8")
        git(self.repo, "add", "new.txt")
        git(self.repo, "commit", "-m", "new")

        self.assertEqual(self._found(), "")

    def test_a_run_that_is_red_or_still_goes_on_is_no_proof(self) -> None:
        for conclusion in ("failure", "cancelled", None):
            with self.subTest(conclusion):
                self._remember({7: conclusion})
                self.assertEqual(self._found(), "")

    def test_the_newest_run_decides(self) -> None:
        self._remember({9: "failure", 7: "success"})
        self.assertEqual(self._found(), "")

        self._remember({7: "failure", 9: "success"})
        self.assertEqual(self._found(), f"tree={self.tree}\n")

    def test_only_the_tests_of_a_pull_request_are_a_proof(self) -> None:
        for source in ({"path": ".github/workflows/other.yml"}, {"event": "push"}):
            with self.subTest(source):
                self._remember({7: "success"}, **source)
                self.assertEqual(self._found(), "")

    def test_the_word_of_a_fork_does_not_count(self) -> None:
        self._remember({7: "success"}, fork=True)

        self.assertEqual(self._found(), "")

    def test_an_expired_proof_does_not_count(self) -> None:
        self._remember({7: "success"}, expired=True)

        self.assertEqual(self._found(), "")

    def test_without_an_answer_of_the_server_all_tests_run(self) -> None:
        self._remember({7: "success"})
        self._install("gh", "#!/bin/sh\nexit 1\n")

        self.assertEqual(self._found(), "")

    def test_a_merged_tip_becomes_stable_after_a_green_pull_request(self) -> None:
        git(self.repo, "switch", "-c", "release")
        git(self.repo, "commit", "--allow-empty", "-m", "tested")
        git(self.repo, "switch", "main")
        git(self.repo, "merge", "--no-ff", "-m", "Merge release", "release")
        git(self.repo, "push", "origin", "main")
        git(self.repo, "switch", "--detach", "release")

        for conclusion, code in (("success", 0), ("failure", 1)):
            with self.subTest(conclusion):
                self._remember({7: conclusion})
                result = self._run(WAIT)
                self.assertEqual(result.returncode, code, result.stderr)

    def test_a_commit_of_main_becomes_stable_only_after_its_own_run(self) -> None:
        self._remember({7: "success"})
        self._install("curl", RED_ON_MAIN)

        self.assertEqual(self._run(WAIT).returncode, 1)


if __name__ == "__main__":
    unittest.main()
