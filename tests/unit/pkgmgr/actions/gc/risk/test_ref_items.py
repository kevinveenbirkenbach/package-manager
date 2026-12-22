from __future__ import annotations

import os
import shutil
import time
import unittest
from unittest.mock import patch

from pkgmgr.actions.gc.risk.sources.ref_items import (
    ADMIN_FILES,
    _prune_cutoff,
    delete_refs,
    ref_items,
)
from tests.support.git_sandbox import git, isolated_root, origin_and_repo
from tests.unit.pkgmgr.actions.gc.risk.risk_fixture import age_admin

OLD_S = 100 * 86400
NOW = 1_000_000_000.0


class TestPruneCutoff(unittest.TestCase):
    def test_parses_the_approxidate_forms_and_falls_back_to_never(self) -> None:
        cases = {
            "3.months.ago": NOW - 3 * 31 * 86400,
            "2 weeks ago": NOW - 14 * 86400,
            "1.day": NOW - 86400,
            "5.Hours.Ago": NOW - 5 * 3600,
            "1.year.ago": NOW - 366 * 86400,
            "now": NOW,
            "all": NOW,
            "never": None,
            "Never": None,
            "2026-01-01": None,
            "3.fortnights.ago": None,
            "": None,
        }
        for value, expected in cases.items():
            with self.subTest(value=value):
                self.assertEqual(_prune_cutoff(value, NOW), expected)


class TestRefItems(unittest.TestCase):
    def setUp(self) -> None:
        self.root = isolated_root(self, {"GIT_ALLOW_PROTOCOL": "file"})
        self.origin, self.repo = origin_and_repo(self.root)
        self.admin = os.path.join(self.repo, ".git", "worktrees")

    def _worktree(self, name: str, *args: str) -> str:
        path = os.path.join(self.root, f"wt-{name}")
        git(self.repo, "worktree", "add", *args, path)
        return path

    def _age(self, gitdir: str) -> None:
        age_admin(gitdir, OLD_S)

    def _plan(self, kind: str, *others: str) -> dict[str, dict]:
        entries, warnings = ref_items([self.repo, *others])
        self.assertEqual(warnings, [])
        return {e["name"]: e for e in entries if e["kind"] == kind}

    def _remote_name(self, ref: str, repo: str) -> str:
        return f"{repo}::{ref}"

    def _stale_branch(self, name: str, start: str) -> None:
        git(self.repo, "push", "origin", f"{start}:refs/heads/{name}")
        git(self.repo, "fetch", "origin")
        git(self.origin, "branch", "-D", name)

    def refs(self) -> str:
        return git(self.repo, "for-each-ref", "--format=%(refname) %(objectname)")

    def test_old_registration_of_existing_branch_is_low_and_removed_alone(
        self,
    ) -> None:
        for name in ("a", "b"):
            shutil.rmtree(self._worktree(name, "-b", name))
        gitdir_a = os.path.join(self.admin, "wt-a")
        gitdir_b = os.path.join(self.admin, "wt-b")
        self._age(gitdir_a)
        self._age(gitdir_b)
        refs = self.refs()

        planned = self._plan("registration")

        self.assertEqual(sorted(planned), [gitdir_a, gitdir_b])
        entry = planned[gitdir_a]
        self.assertEqual(entry["risk"], "low")
        self.assertEqual(entry["branch"], "a")
        self.assertEqual(entry["head"], git(self.repo, "rev-parse", "a"))
        self.assertEqual(delete_refs(entry), "done")
        self.assertFalse(os.path.exists(gitdir_a))
        self.assertTrue(os.path.isdir(gitdir_b))
        self.assertEqual(self.refs(), refs)
        self.assertEqual(sorted(self._plan("registration")), [gitdir_b])

    def test_registration_within_prune_expire_is_medium(self) -> None:
        shutil.rmtree(self._worktree("a", "-b", "a"))
        gitdir = os.path.join(self.admin, "wt-a")
        cases = (
            (None, False, "medium", "3.months.ago"),
            ("never", True, "medium", "never"),
            ("someday", True, "medium", "someday"),
            ("1.week.ago", True, "low", "1.week.ago"),
            ("1.week.ago", False, "medium", "1.week.ago"),
            ("now", False, "low", "now"),
        )
        for expire, old, risk, shown in cases:
            with self.subTest(expire=expire, old=old):
                if expire is not None:
                    git(self.repo, "config", "gc.worktreePruneExpire", expire)
                now = time.time()
                for name in reversed(ADMIN_FILES):
                    path = os.path.join(gitdir, name)
                    if os.path.lexists(path):
                        os.utime(path, (now, now), follow_symlinks=False)
                if old:
                    self._age(gitdir)

                entry = self._plan("registration")[gitdir]

                self.assertEqual(entry["risk"], risk)
                self.assertIn(f"gc.worktreePruneExpire ({shown})", entry["reason"])

    def test_detached_registration_with_unreferenced_commit_is_high(self) -> None:
        path = self._worktree("d", "--detach")
        git(path, "commit", "--allow-empty", "-m", "only here")
        head = git(path, "rev-parse", "HEAD")
        shutil.rmtree(path)
        self._age(os.path.join(self.admin, "wt-d"))

        entry = self._plan("registration")[os.path.join(self.admin, "wt-d")]

        self.assertEqual(entry["risk"], "high")
        self.assertEqual(
            entry["reason"],
            f"HEAD {head} is reachable only through this registration",
        )
        self.assertIsNone(entry["branch"])
        self.assertTrue(delete_refs(entry).startswith("skipped:"))
        self.assertTrue(os.path.isdir(entry["gitdir"]))

    def test_registration_held_only_by_a_stale_remote_ref_is_high(self) -> None:
        path = self._worktree("d", "--detach")
        git(path, "commit", "--allow-empty", "-m", "pushed then deleted")
        head = git(path, "rev-parse", "HEAD")
        self._stale_branch("tmp", head)
        shutil.rmtree(path)
        gitdir = os.path.join(self.admin, "wt-d")
        self._age(gitdir)

        entry = self._plan("registration")[gitdir]

        self.assertEqual(entry["risk"], "high")
        self.assertTrue(delete_refs(entry).startswith("skipped:"))
        self.assertTrue(os.path.isdir(gitdir))

    def test_unlistable_registrations_become_a_warning(self) -> None:
        shutil.rmtree(self._worktree("a", "-b", "a"))
        real = os.listdir

        def listdir(path: str) -> list[str]:
            if str(path).endswith("worktrees"):
                raise PermissionError(13, "Permission denied", path)
            return real(path)

        with patch.object(os, "listdir", listdir):
            entries, warnings = ref_items([self.repo])

        self.assertEqual([e for e in entries if e["kind"] == "registration"], [])
        self.assertEqual(len(warnings), 1)
        self.assertIn("Permission denied", warnings[0])

    def test_ref_deleted_on_remote_is_low_and_dropped_alone(self) -> None:
        for name in ("gone", "kept"):
            git(self.repo, "branch", name, "main")
            git(self.repo, "push", "origin", name)
        git(self.origin, "branch", "-D", "gone")
        refs = set(self.refs().splitlines())

        planned = self._plan("remote-ref")

        name = self._remote_name("refs/remotes/origin/gone", self.repo)
        self.assertEqual(sorted(planned), [name])
        entry = planned[name]
        self.assertEqual(entry["risk"], "low")
        self.assertEqual(entry["remote"], "origin")
        self.assertEqual(entry["ref"], "refs/remotes/origin/gone")
        self.assertEqual(entry["repo"], self.repo)
        self.assertEqual(delete_refs(entry), "done")
        dropped = refs - set(self.refs().splitlines())
        self.assertEqual({line.split()[0] for line in dropped}, {entry["ref"]})
        self.assertEqual(set(self.refs().splitlines()) - refs, set())
        self.assertTrue(delete_refs(entry).startswith("skipped:"))

    def test_stale_refs_holding_the_only_copy_are_medium(self) -> None:
        git(self.repo, "switch", "-c", "work")
        git(self.repo, "commit", "--allow-empty", "-m", "one")
        git(self.repo, "commit", "--allow-empty", "-m", "two")
        git(self.repo, "switch", "main")
        self._stale_branch("x", "work")
        self._stale_branch("y", "work")
        git(self.repo, "branch", "-D", "work")

        planned = self._plan("remote-ref")

        for ref in ("refs/remotes/origin/x", "refs/remotes/origin/y"):
            with self.subTest(ref=ref):
                entry = planned[self._remote_name(ref, self.repo)]
                self.assertEqual(entry["risk"], "medium")
                self.assertEqual(
                    entry["reason"], "commits 2 reachable only through this ref"
                )

    def test_unsafe_repository_config_skips_the_remote_prune(self) -> None:
        self._stale_branch("gone", "main")
        git(self.repo, "config", "core.sshCommand", "false")

        entries, warnings = ref_items([self.repo])

        self.assertEqual([e for e in entries if e["kind"] == "remote-ref"], [])
        prefix = f"{self.repo}: remote prune skipped"
        self.assertEqual(
            warnings, [f"{prefix}: the repository config sets core.sshcommand"]
        )

    def test_remote_prune_runs_ssh_in_batch_mode(self) -> None:
        bin_dir = os.path.join(self.root, "bin")
        record = os.path.join(self.root, "ssh-argv")
        os.makedirs(bin_dir)
        fake = os.path.join(bin_dir, "ssh")
        with open(fake, "w") as fh:
            fh.write(f'#!/bin/sh\necho "$@" > {record}\nexit 1\n')
        os.chmod(fake, 0o755)
        git(self.repo, "remote", "set-url", "origin", "ssh://host.invalid/x")
        os.environ["PATH"] = bin_dir + os.pathsep + os.environ["PATH"]
        os.environ["GIT_ALLOW_PROTOCOL"] = "file:ssh"
        os.environ["GIT_SSH_COMMAND"] = "echo prompting"

        entries, warnings = ref_items([self.repo])

        self.assertEqual([e for e in entries if e["kind"] == "remote-ref"], [])
        self.assertEqual(len(warnings), 1)
        self.assertIn("remote origin", warnings[0])
        with open(record) as fh:
            argv = fh.read().split()
        self.assertEqual(argv[:2], ["-oBatchMode=yes", "-oConnectTimeout=10"])

    def test_same_ref_in_two_repositories_gets_two_names(self) -> None:
        git(self.repo, "push", "origin", "main:refs/heads/gone")
        other = os.path.join(self.root, "other")
        git(self.root, "clone", self.origin, other)
        git(self.repo, "fetch", "origin")
        git(self.origin, "branch", "-D", "gone")
        ref = "refs/remotes/origin/gone"

        planned = self._plan("remote-ref", other)

        self.assertEqual(
            sorted(planned),
            sorted([self._remote_name(ref, self.repo), self._remote_name(ref, other)]),
        )
        self.assertEqual(
            delete_refs(planned[self._remote_name(ref, self.repo)]), "done"
        )
        self.assertEqual(
            sorted(self._plan("remote-ref", other)), [self._remote_name(ref, other)]
        )

    def test_mirror_refspec_never_plans_a_local_branch(self) -> None:
        git(self.repo, "branch", "local-only", "main")
        git(
            self.repo,
            "config",
            "--add",
            "remote.origin.fetch",
            "+refs/heads/*:refs/heads/*",
        )

        entries, warnings = ref_items([self.repo])

        refs = {e["ref"] for e in entries if e["kind"] == "remote-ref"}
        self.assertNotIn("refs/heads/local-only", refs)
        self.assertEqual(len(warnings), 1)
        self.assertIn("outside refs/remotes/ kept", warnings[0])
        self.assertIn("refs/heads/local-only", self.refs())


if __name__ == "__main__":
    unittest.main()
