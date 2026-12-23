from __future__ import annotations

import os
import shutil
import subprocess
import unittest
from pathlib import Path

from tests.support.git_sandbox import git, isolated_root, origin_and_repo

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPT = (
    REPO_ROOT
    / "scripts"
    / "github"
    / "mark-stable"
    / "mark-stable-if-highest-version.sh"
)

NOTHING = "0" * 40
RECORD_CHANGES = "#!/bin/sh\ncat >> changes\n"
REFUSE_ALL_BUT_DELETION = '#!/bin/sh\n[ -z "$(echo "$3" | tr -d 0)" ]\n'
GIT_WITH_A_RIVAL = """#!/bin/sh
if [ "$1" = push ] && [ ! -e "$RIVAL_DONE" ]; then
  : > "$RIVAL_DONE"
  "$REAL_GIT" -C "$RIVAL" push -q origin "$RIVAL_VERSION"
  "$REAL_GIT" -C "$RIVAL" push -q -f origin "$RIVAL_VERSION^{commit}:refs/tags/stable"
fi
exec "$REAL_GIT" "$@"
"""


class MarkStableTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = isolated_root(self, {})
        self.origin, self.author = origin_and_repo(self.root)
        self.hook("post-receive", RECORD_CHANGES)

    def hook(self, name: str, script: str) -> None:
        path = Path(self.origin, "hooks", name)
        path.write_text(script, encoding="utf-8")
        path.chmod(0o700)

    def tag(self, name: str) -> str:
        git(self.author, "commit", "--allow-empty", "-m", name)
        git(self.author, "tag", name)
        return git(self.author, "rev-parse", "HEAD")

    def release(self, name: str) -> str:
        sha = self.tag(name)
        git(self.author, "push", "origin", name)
        return sha

    def job(self, version: str) -> str:
        checkout = os.path.join(self.root, f"job-{version}")
        git(self.root, "clone", "--branch", version, self.origin, checkout)
        return checkout

    def run_job(
        self, checkout: str, version: str, **env: str
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["bash", str(SCRIPT)],
            cwd=checkout,
            env={
                **os.environ,
                "GITHUB_REF": f"refs/tags/{version}",
                "GITHUB_SHA": git(checkout, "rev-parse", "HEAD"),
                **env,
            },
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )

    def mark(self, version: str) -> subprocess.CompletedProcess[str]:
        return self.run_job(self.job(version), version)

    def mark_beside(self, rival: str, version: str) -> subprocess.CompletedProcess[str]:
        programs = Path(self.root, "bin")
        programs.mkdir()
        fake = programs / "git"
        fake.write_text(GIT_WITH_A_RIVAL, encoding="utf-8")
        fake.chmod(0o700)
        return self.run_job(
            self.job(version),
            version,
            PATH=f"{programs}{os.pathsep}{os.environ['PATH']}",
            REAL_GIT=str(shutil.which("git")),
            RIVAL=self.author,
            RIVAL_VERSION=rival,
            RIVAL_DONE=os.path.join(self.root, "rival-done"),
        )

    def stable(self) -> str:
        return git(
            self.origin, "for-each-ref", "--format=%(objectname)", "refs/tags/stable"
        )

    def stable_changes(self) -> list[list[str]]:
        changes = Path(self.origin, "changes").read_text(encoding="utf-8")
        return [
            line.split()[:2]
            for line in changes.splitlines()
            if line.endswith(" refs/tags/stable")
        ]

    def test_stable_moves_from_release_to_release_without_a_gap(self) -> None:
        first = self.release("v1.9.0")
        self.assertEqual(self.mark("v1.9.0").returncode, 0)
        second = self.release("v1.10.0")

        result = self.mark("v1.10.0")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.stable_changes(), [[NOTHING, first], [first, second]])

    def test_a_refused_push_fails_and_leaves_the_old_stable(self) -> None:
        old = self.release("v1.0.0")
        git(self.author, "push", "origin", f"{old}:refs/tags/stable")
        self.release("v1.1.0")
        self.hook("update", REFUSE_ALL_BUT_DELETION)

        result = self.mark("v1.1.0")

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("hook declined", result.stderr)
        self.assertEqual(self.stable(), old)

    def test_a_lower_version_whose_job_ends_last_leaves_stable(self) -> None:
        self.release("v1.0.0")
        waiting = self.job("v1.0.0")
        higher = self.release("v1.1.0")
        self.assertEqual(self.mark("v1.1.0").returncode, 0)

        result = self.run_job(waiting, "v1.0.0")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.stable(), higher)

    def test_a_higher_version_marked_during_the_push_stays_stable(self) -> None:
        self.release("v1.0.0")
        higher = self.tag("v1.1.0")

        result = self.mark_beside("v1.1.0", "v1.0.0")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.stable_changes(), [[NOTHING, higher]])

    def test_a_lower_version_marked_during_the_push_is_replaced(self) -> None:
        lower = self.release("v1.0.0")
        higher = self.release("v1.1.0")

        result = self.mark_beside("v1.0.0", "v1.1.0")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.stable_changes(), [[NOTHING, lower], [lower, higher]])

    def test_only_a_release_becomes_stable(self) -> None:
        for tag in ("v1.1.0-rc1", "vendor-import"):
            with self.subTest(tag=tag):
                self.release(tag)

                result = self.mark(tag)

                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(self.stable(), "")

    def test_a_tag_that_is_no_release_does_not_hold_a_release_back(self) -> None:
        self.release("v1.1.0-rc1")
        self.release("vendor-import")
        release = self.release("v1.1.0")

        result = self.mark("v1.1.0")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.stable(), release)


if __name__ == "__main__":
    unittest.main()
