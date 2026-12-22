from __future__ import annotations

import io
import json
import os
import shutil
import subprocess
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

from pkgmgr.actions.branch.gc_forge import ForgeFacts
from pkgmgr.actions.gc.risk import docker_items, plan
from pkgmgr.actions.gc.risk.sources import compose_items, nix_items
from pkgmgr.actions.gc.risk.sources.ignored_items import delete_ignored
from pkgmgr.actions.gc.risk.sources.ref_items import delete_refs
from pkgmgr.actions.gc.risk.sources.store_items import KEPT_CLONE
from tests.support.git_sandbox import git, isolated_root, origin_and_repo
from tests.unit.pkgmgr.actions.gc.risk.risk_fixture import (
    FakeComposeDocker,
    age_admin,
    compose_container,
    git_argv,
    labelled,
    risk_host,
    start,
)

GONE_IMAGE = "sha256:" + "a" * 64
LIVE_IMAGE = "sha256:" + "c" * 64
OLD_S = 100 * 86400
REAL_RUN = subprocess.run
COMPOSE_RISKS = {
    "compose-container": "medium",
    "compose-network": "medium",
    "compose-image": "medium",
    "compose-volume": "high",
}


def write(path: str, text: str) -> None:
    with open(path, "w") as fh:
        fh.write(text)


def compose_objects(gone_dir: str, live_dir: str) -> dict[str, list[dict]]:
    return {
        "container": [
            compose_container("c-gone", "gone", gone_dir, GONE_IMAGE),
            compose_container("c-live", "live", live_dir, LIVE_IMAGE),
        ],
        "network": [
            labelled("Id", "n-gone", "gone"),
            labelled("Id", "n-live", "live"),
        ],
        "volume": [
            labelled("Name", "gone_data", "gone"),
            labelled("Name", "live_data", "live"),
        ],
        "image": [
            {"Id": GONE_IMAGE, "Size": 1234},
            {"Id": LIVE_IMAGE, "Size": 5678},
        ],
    }


def no_nix(args: list[str]) -> str:
    raise FileNotFoundError(args[0])


def no_docker(_args: list[str]) -> str:
    raise FileNotFoundError("docker")


class TestGcRiskCleanup(unittest.TestCase):
    def setUp(self) -> None:
        self.root = isolated_root(self, {"GIT_ALLOW_PROTOCOL": "file"})
        self.origin, self.repo = origin_and_repo(self.root)
        start(self, patch("subprocess.run", self._guarded_run))
        self._ignored()
        self._clones()
        self._registrations()
        self._stale_remote_ref()
        self.tmp = os.path.join(self.root, "scratch")
        os.makedirs(self.tmp)
        self.docker = FakeComposeDocker(
            compose_objects(os.path.join(self.root, "gone-checkout"), self.repo)
        )

    def _guarded_run(self, cmd, *args, **kwargs):
        git_argv(cmd)
        return REAL_RUN(cmd, *args, **kwargs)

    def _ignored(self) -> None:
        write(os.path.join(self.repo, ".gitignore"), ".env\nbuild/\ncfg/\n.state/\n")
        git(self.repo, "add", ".gitignore")
        git(self.repo, "commit", "-m", "ignore")
        git(self.repo, "push", "origin", "main")
        self.env = os.path.join(self.repo, ".env")
        write(self.env, "PLACEHOLDER=1\n")
        self.cfg = os.path.join(self.repo, "cfg")
        os.makedirs(self.cfg)
        write(os.path.join(self.cfg, ".env"), "PLACEHOLDER=1\n")
        self.build = os.path.join(self.repo, "build")
        os.makedirs(self.build)
        write(os.path.join(self.build, "out.o"), "x" * 4096)

    def _clones(self) -> None:
        self.clean = os.path.join(self.repo, ".state", "clean")
        self.dirty = os.path.join(self.repo, ".state", "dirty")
        for path in (self.clean, self.dirty):
            git(self.root, "clone", "--shared", self.repo, path)
        write(os.path.join(self.dirty, "draft.txt"), "x")
        self.objects = os.path.join(self.repo, ".git", "objects")

    def _registrations(self) -> None:
        admin = os.path.join(self.repo, ".git", "worktrees")
        kept = os.path.join(self.root, "wt-kept")
        git(self.repo, "worktree", "add", "-b", "kept", kept)
        detached = os.path.join(self.root, "wt-lost")
        git(self.repo, "worktree", "add", "--detach", detached)
        git(detached, "commit", "--allow-empty", "-m", "only here")
        for path in (kept, detached):
            shutil.rmtree(path)
        self.low_gitdir = os.path.join(admin, "wt-kept")
        self.high_gitdir = os.path.join(admin, "wt-lost")
        age_admin(self.low_gitdir, OLD_S)
        age_admin(self.high_gitdir, OLD_S)

    def _stale_remote_ref(self) -> None:
        git(self.repo, "push", "origin", "main:refs/heads/gone")
        git(self.repo, "fetch", "origin")
        git(self.origin, "branch", "-D", "gone")
        self.remote_ref = f"{self.repo}::refs/remotes/origin/gone"

    def request(self, level: str, apply: bool, picks: tuple[str, ...]):
        return plan.RiskRequest(
            level=level,
            apply=apply,
            as_json=True,
            owners_file=None,
            include=[],
            exclude=[],
            merged_into=[],
            sizes=False,
            min_age=None,
            hooks={},
            tmp_root=self.tmp,
            picks=picks,
        )

    def plan_high(self) -> tuple[int, dict, str]:
        return self.run_gc("high", False, ())

    def pick(self, *picks: str) -> tuple[int, dict, str]:
        return self.run_gc("high", False, picks)

    def run_gc(
        self, level: str, apply: bool, picks: tuple[str, ...]
    ) -> tuple[int, dict, str]:
        out, err = io.StringIO(), io.StringIO()
        with (
            risk_host(True, [], ForgeFacts(), no_docker),
            patch.object(docker_items, "_docker", side_effect=no_docker),
            patch.object(compose_items, "_docker", side_effect=self.docker),
            patch.object(nix_items, "_nix", side_effect=no_nix),
            redirect_stdout(out),
            redirect_stderr(err),
        ):
            code = plan.risk_cleanup([self.repo], self.request(level, apply, picks))
        return code, json.loads(out.getvalue()), err.getvalue()

    def items(self, printed: dict, kind: str) -> dict[str, dict]:
        return {e["name"]: e for e in printed["items"] if e["kind"] == kind}

    def loose(self) -> str:
        counts = git(self.repo, "count-objects", "-v").splitlines()
        return next(line for line in counts if line.startswith("count: "))

    def assert_untouched(self) -> None:
        for path in (
            self.clean,
            self.dirty,
            self.env,
            self.cfg,
            self.build,
            self.low_gitdir,
            self.high_gitdir,
        ):
            self.assertTrue(os.path.lexists(path), path)
        self.assertEqual(self.docker.removals(), [])

    def test_borrowed_objects_are_high_with_their_borrowers(self) -> None:
        code, printed, _ = self.plan_high()
        self.assertEqual(code, 0)
        entry = self.items(printed, "objects")[self.objects]
        self.assertEqual(entry["risk"], "high")
        self.assertEqual(entry["borrowed_by"], [self.clean, self.dirty])
        self.assertIn(self.dirty, entry["reason"])

    def test_state_clones_are_high_with_what_keeps_them(self) -> None:
        _, printed, _ = self.plan_high()
        clones = self.items(printed, "clone")
        self.assertEqual(clones[self.clean]["risk"], "high")
        self.assertEqual(clones[self.clean]["reason"], KEPT_CLONE)
        self.assertEqual(clones[self.dirty]["risk"], "high")
        self.assertIn("untracked", clones[self.dirty]["reason"])

    def test_gone_compose_project_is_offered_and_a_live_one_is_not(self) -> None:
        _, printed, _ = self.plan_high()
        compose = [e for e in printed["items"] if e["kind"] in COMPOSE_RISKS]
        self.assertEqual({e["kind"]: e["risk"] for e in compose}, COMPOSE_RISKS)
        self.assertEqual({e["compose_project"] for e in compose}, {"gone"})
        self.assertEqual(
            sorted(e["name"] for e in compose),
            sorted(["c-gone", "n-gone", GONE_IMAGE, "gone_data"]),
        )

    def test_secrets_are_never_offered_and_forged_entries_are_skipped(self) -> None:
        _, printed, _ = self.plan_high()
        ignored = self.items(printed, "ignored")
        self.assertEqual(sorted(ignored), [self.build])
        self.assertEqual(ignored[self.build]["risk"], "medium")
        self.assertTrue(
            any("kept as secrets" in w for w in printed["warnings"]),
            printed["warnings"],
        )
        template = ignored[self.build]
        for path in (self.env, self.cfg):
            forged = {**template, "name": path}
            self.assertEqual(
                delete_ignored(forged), "skipped: is or holds a secret entry"
            )
        self.assertTrue(os.path.exists(self.env))
        self.assertTrue(os.path.exists(os.path.join(self.cfg, ".env")))

    def test_registrations_by_reachability_and_the_unreachable_one_refuses(
        self,
    ) -> None:
        _, printed, _ = self.plan_high()
        registrations = self.items(printed, "registration")
        self.assertEqual(registrations[self.low_gitdir]["risk"], "low")
        self.assertEqual(registrations[self.high_gitdir]["risk"], "high")
        self.assertTrue(
            delete_refs(registrations[self.high_gitdir]).startswith("skipped:")
        )
        self.assertTrue(os.path.isdir(self.high_gitdir))

    def test_stale_remote_ref_and_nix_warning_appear_without_removal(self) -> None:
        code, printed, _ = self.plan_high()
        self.assertEqual(code, 0)
        self.assertEqual(
            self.items(printed, "remote-ref")[self.remote_ref]["risk"], "low"
        )
        self.assertIn("nix unavailable: not installed", printed["warnings"])
        self.assertTrue(all(e["result"] is None for e in printed["items"]))
        self.assertIn("refs/remotes/origin/gone", git(self.repo, "for-each-ref"))
        self.assert_untouched()

    def test_picks_of_high_items_are_refused_before_any_delete(self) -> None:
        picks = (
            f"objects:{self.objects}",
            f"clone:{self.dirty}",
            "compose-volume:gone_data",
            f"clone:{self.clean}",
            f"ignored:{self.build}",
        )
        before = self.loose()
        code, printed, err = self.pick(*picks)
        self.assertEqual(code, 2)
        for key in picks[:4]:
            kind, name = key.split(":", 1)
            self.assertEqual(self.items(printed, kind)[name]["result"], plan.PICK_HIGH)
            self.assertIn(f"Refusing: pick {key} is planned high", err)
        self.assertIsNone(self.items(printed, "ignored")[self.build]["result"])
        self.assertEqual(self.loose(), before)
        self.assert_untouched()

    def test_pick_removes_exactly_the_chosen_medium_items(self) -> None:
        code, printed, _ = self.pick(
            f"ignored:{self.build}", "compose-container:c-gone"
        )
        self.assertEqual(code, 0)
        self.assertEqual(self.items(printed, "ignored")[self.build]["result"], "done")
        self.assertFalse(os.path.exists(self.build))
        self.assertTrue(os.path.isdir(self.clean))
        self.assertTrue(os.path.isdir(self.dirty))
        self.assertEqual(self.docker.removals(), [["container", "rm", "c-gone"]])
        self.assertTrue(os.path.isfile(self.env))
        self.assertTrue(os.path.isdir(self.low_gitdir))

    def test_apply_low_removes_the_low_registration_admin_dir_only(self) -> None:
        code, printed, _ = self.run_gc("low", True, ())
        self.assertEqual(code, 0)
        self.assertEqual(
            self.items(printed, "registration")[self.low_gitdir]["result"], "done"
        )
        self.assertFalse(os.path.exists(self.low_gitdir))
        self.assertTrue(os.path.isdir(self.high_gitdir))
        self.assertEqual(
            git(self.repo, "rev-parse", "kept"), git(self.repo, "rev-parse", "main")
        )
        for path in (self.clean, self.dirty, self.env, self.cfg, self.build):
            self.assertTrue(os.path.lexists(path), path)
        self.assertEqual(self.docker.removals(), [])


if __name__ == "__main__":
    unittest.main()
