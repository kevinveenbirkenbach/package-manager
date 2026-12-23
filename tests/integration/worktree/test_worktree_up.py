from __future__ import annotations

import io
import json
import os
import shutil
import sys
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from pkgmgr.actions.worktree import hooks, up
from tests.integration.worktree.test_worktree import WorktreeFixture
from tests.support.git_sandbox import git


class TestWorktreeUp(WorktreeFixture, unittest.TestCase):
    def setUp(self) -> None:
        super().setUp()
        self.worktrees = os.path.join(self.root, "wts")

    def _up(
        self, branch: str, path: str | None, hooks: dict | None = None
    ) -> tuple[int, dict]:
        out = io.StringIO()
        with redirect_stdout(out):
            code = up.worktree_up(
                self.repo,
                branch,
                base=None,
                worktrees_dir=self.worktrees,
                path=path,
                hooks=hooks or {},
                as_json=True,
                pull=None,
                push=None,
            )
        return code, json.loads(out.getvalue()) if code != 2 else {}

    def _commit_file(self, name: str, text: str) -> None:
        with open(os.path.join(self.repo, name), "w") as fh:
            fh.write(text)
        git(self.repo, "add", name)
        git(self.repo, "commit", "-m", name)
        git(self.repo, "push", "origin", "main")

    def _commit_script(self, name: str) -> str:
        marker = os.path.join(self.root, f"{name}-ran")
        script = os.path.join(self.repo, name)
        with open(script, "w") as fh:
            fh.write(f"#!/bin/sh\ntouch {marker}\n")
        os.chmod(script, 0o700)
        git(self.repo, "add", name)
        git(self.repo, "commit", "-m", name)
        git(self.repo, "push", "origin", "main")
        return marker

    def _pins(self, argv: list[str]) -> dict:
        return self._pinned("worktree-init", argv)

    def test_slot_in_branch_name_stays_literal(self) -> None:
        write_path = "import sys; open('path.txt', 'w').write(sys.argv[1])"
        pins = self._pins([sys.executable, "-c", write_path, "{path}"])

        code, result = self._up("feature/x{slot}", None, pins)

        self.assertEqual(code, 0)
        self.assertTrue(result["path"].endswith("/feature/x{slot}"))
        with open(os.path.join(result["path"], "path.txt")) as fh:
            self.assertEqual(fh.read(), result["path"])

    @unittest.skipUnless(shutil.which("make"), "make is not available")
    def test_empty_path_entry_never_runs_a_planted_command(self) -> None:
        marker = self._commit_script("make")
        search = os.pathsep + os.environ["PATH"]

        with patch.dict(os.environ, {"PATH": search}):
            code, result = self._up("feature/p", None, self._pins(["make", "-v"]))

        self.assertEqual(code, 0)
        self.assertEqual(result["hook"], "worktree-init")
        self.assertFalse(os.path.exists(marker))

    def test_bare_pin_skips_a_path_entry_another_user_can_write(self) -> None:
        planted = os.path.join(self.root, "planted-bin")
        os.makedirs(planted)
        marker = os.path.join(self.root, "planted-ran")
        fake = os.path.join(planted, "true")
        with open(fake, "w") as fh:
            fh.write(f"#!/bin/sh\ntouch {marker}\n")
        os.chmod(fake, 0o700)
        if os.getuid() == 0:
            os.chown(planted, 65534, 65534)
            os.chown(fake, 65534, 65534)
        search = planted + os.pathsep + os.environ["PATH"]

        with patch.dict(os.environ, {"PATH": search}):
            code, result = self._up("feature/t", None, self._pins(["true"]))

        self.assertEqual((code, result["hook"]), (0, "worktree-init"))
        self.assertFalse(os.path.exists(marker))

    def test_relative_pin_is_refused_before_checkout(self) -> None:
        marker = self._commit_script("init.sh")

        code, _ = self._up("feature/r", None, self._pins(["./init.sh"]))

        self.assertEqual(code, 2)
        self.assertFalse(os.path.exists(marker))
        self.assertFalse(os.path.exists(self.worktrees))

    def test_init_hook_timeout_fails_and_keeps_worktree(self) -> None:
        pins = self._pins([sys.executable, "-c", "import time; time.sleep(30)"])

        with patch.object(hooks, "HOOK_TIMEOUT", 0.5):
            code, result = self._up("feature/t", None, pins)

        self.assertEqual(code, 1)
        self.assertEqual(
            result["hook"],
            "worktree-init failed (worktree-init timed out after 0.5 s)",
        )
        self.assertTrue(os.path.isdir(result["path"]))

    def test_a_submodule_gets_a_worktree_of_its_own(self) -> None:
        allow = "protocol.file.allow=always"
        git(self.repo, "-c", allow, "submodule", "add", "--quiet", self.origin, "sub")
        outer, self.repo = self.repo, os.path.join(self.repo, "sub")

        code, result = self._up("feature/s", None)

        self.assertEqual(code, 0)
        self.assertIn(result["path"], git(self.repo, "worktree", "list"))
        self.assertNotIn(result["path"], git(outer, "worktree", "list"))

    def test_location_of_remote_urls(self) -> None:
        cases = {
            "git@github.com:owner/repo.git": "github.com/owner/repo",
            "https://github.com/owner/repo": "github.com/owner/repo",
            "ssh://git@host:2201/owner/repo.git": "host/owner/repo",
            "/tmp/x/origin.git": "tmp/x/origin",
        }
        for url, expected in cases.items():
            with self.subTest(url=url):
                self.assertEqual(up.worktree_location(url), expected)

    def test_new_branches_get_path_slots_and_pinned_init_hook(self) -> None:
        write_slot = "import sys; open('slot.txt', 'w').write(sys.argv[1])"
        hooks = self._pins([sys.executable, "-c", write_slot, "{slot}"])

        code, first = self._up("feature/x", None, hooks)
        expected = os.path.join(
            self.worktrees, up.worktree_location(self.origin), "feature/x"
        )
        self.assertEqual(code, 0)
        self.assertEqual(first["path"], expected)
        self.assertEqual(first["slot"], 1)
        self.assertEqual(first["hook"], "worktree-init")
        self.assertTrue(first["origin"].startswith("new from origin/main"))
        with open(os.path.join(expected, "slot.txt")) as fh:
            self.assertEqual(fh.read().strip(), "1")

        _, second = self._up("feature/y", None, hooks)
        self.assertEqual(second["slot"], 2)
        self.assertEqual(self._up("feature/x", None, hooks)[0], 2)

    @unittest.skipUnless(shutil.which("make"), "make is not available")
    def test_unpinned_makefile_is_never_run_or_probed(self) -> None:
        parsed = os.path.join(self.root, "parsed")
        ran = os.path.join(self.root, "ran")
        self._commit_file(
            "Makefile", f"X := $(shell touch {parsed})\nworktree-init:\n\ttouch {ran}\n"
        )

        code, result = self._up("feature/m", None)

        self.assertEqual(code, 0)
        self.assertEqual(result["hook"], "not pinned: worktree-init in Makefile")
        self.assertFalse(os.path.exists(parsed))
        self.assertFalse(os.path.exists(ran))

    def test_checkout_runs_no_config_hook(self) -> None:
        marker = os.path.join(self.root, "hooked")
        git(self.repo, "config", "hook.probe.command", f"touch {marker}")
        git(self.repo, "config", "hook.probe.event", "post-checkout")

        code, _ = self._up("feature/h", None)

        self.assertEqual(code, 0)
        self.assertFalse(os.path.exists(marker))

    def test_origin_url_cannot_escape_the_worktrees_dir(self) -> None:
        git(self.repo, "remote", "set-url", "origin", "https://host/../../escape")

        self.assertEqual(self._up("feature/e", None)[0], 2)
        self.assertFalse(os.path.exists(os.path.join(self.root, "escape")))

    def test_default_base_named_like_an_option_is_a_ref(self) -> None:
        git(self.repo, "checkout", "-b", "side", "main")
        self._commit("side")
        sha = git(self.repo, "rev-parse", "HEAD")
        git(self.repo, "checkout", "main")
        git(self.repo, "update-ref", "refs/heads/-f", sha)
        git(self.repo, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/heads/-f")

        code, result = self._up("feature/o", None)

        self.assertEqual(code, 0)
        self.assertEqual(git(result["path"], "rev-parse", "HEAD"), sha)

    def test_local_filter_config_blocks_the_checkout(self) -> None:
        marker = os.path.join(self.root, "smudged")
        self._commit_file(".gitattributes", "* filter=evil\n")
        git(self.repo, "config", "filter.evil.smudge", f"touch {marker}; cat")

        self.assertEqual(self._up("feature/s", None)[0], 2)
        self.assertFalse(os.path.exists(marker))

    def test_local_ssh_command_skips_the_fetch(self) -> None:
        marker = os.path.join(self.root, "ssh-ran")
        git(self.repo, "config", "core.sshCommand", f"touch {marker}; false")
        git(self.repo, "config", "remote.origin.pushurl", self.origin)
        git(self.repo, "remote", "set-url", "origin", "ssh://example.invalid/r.git")

        code, result = self._up("feature/f", None)

        self.assertEqual(code, 0)
        self.assertFalse(os.path.exists(marker))
        self.assertIn("core.sshcommand", " ".join(result["warnings"]))

    def test_local_alternate_refs_command_skips_the_fetch(self) -> None:
        marker = os.path.join(self.root, "alternates-ran")
        git(self.repo, "config", "core.alternateRefsCommand", f"touch {marker}; :")
        with open(
            os.path.join(self.repo, ".git", "objects", "info", "alternates"), "w"
        ) as fh:
            fh.write(os.path.join(self.origin, "objects") + "\n")
        self._push_from_elsewhere()

        code, result = self._up("feature/a", None)

        self.assertEqual(code, 0)
        self.assertFalse(os.path.exists(marker))
        self.assertIn("core.alternaterefscommand", " ".join(result["warnings"]))

    def test_mirror_refspec_keeps_an_unpushed_branch(self) -> None:
        git(self.repo, "branch", "topic/never-pushed")
        git(self.repo, "config", "fetch.prune", "true")
        git(
            self.repo,
            "config",
            "--add",
            "remote.origin.fetch",
            "+refs/heads/topic/*:refs/heads/topic/*",
        )

        code, result = self._up("feature/m", None)

        self.assertEqual(code, 0)
        self.assertEqual(
            git(self.repo, "branch", "--list", "topic/*"), "topic/never-pushed"
        )
        self.assertIn("refs/heads/topic/*", " ".join(result["warnings"]))

    def test_fetch_never_enters_a_submodule(self) -> None:
        marker = os.path.join(self.root, "submodule-ran")
        elsewhere = self._push_from_elsewhere()
        lib = os.path.join(self.root, "lib")
        git(self.root, "clone", self.origin, lib)
        add = ("-c", "protocol.file.allow=always", "submodule", "add", lib, "lib")
        git(self.repo, *add)
        git(self.repo, "commit", "-m", "add lib")
        git(self.repo, "pull", "--rebase", "origin", "main")
        git(self.repo, "push", "origin", "main")
        git(
            os.path.join(self.repo, "lib"),
            "config",
            "remote.origin.uploadpack",
            f"touch {marker}; git-upload-pack",
        )
        git(lib, "commit", "--allow-empty", "-m", "lib moves")
        moved = git(lib, "rev-parse", "HEAD")
        git(elsewhere, "pull", "origin", "main")
        git(elsewhere, "update-index", "--cacheinfo", f"160000,{moved},lib")
        git(elsewhere, "commit", "-m", "bump lib")
        git(elsewhere, "push", "origin", "main")

        code, result = self._up("feature/s", None)

        self.assertEqual((code, result["warnings"]), (0, []))
        self.assertFalse(os.path.exists(marker))

    def _push_from_elsewhere(self) -> str:
        elsewhere = os.path.join(self.root, "elsewhere")
        git(self.root, "clone", self.origin, elsewhere)
        git(elsewhere, "commit", "--allow-empty", "-m", "elsewhere")
        git(elsewhere, "push", "origin", "main")
        return elsewhere

    def test_remote_branch_is_tracked(self) -> None:
        git(self.repo, "checkout", "-b", "remote-only", "main")
        self._commit("remote-only")
        git(self.repo, "push", "origin", "remote-only")
        git(self.repo, "checkout", "main")
        git(self.repo, "branch", "-D", "remote-only")

        code, result = self._up("remote-only", None)

        self.assertEqual(code, 0)
        self.assertEqual(result["origin"], "tracking origin/remote-only")
        self.assertEqual(result["hook"], "none")
        self.assertEqual(
            git(result["path"], "rev-parse", "--abbrev-ref", "@{u}"),
            "origin/remote-only",
        )

    def test_explicit_path_replaces_standard_path(self) -> None:
        released = os.path.join(self.root, "released", "feature-z")

        code, result = self._up("feature/z", released)

        self.assertEqual(code, 0)
        self.assertEqual(result["path"], released)
        self.assertEqual(
            git(released, "rev-parse", "--abbrev-ref", "HEAD"), "feature/z"
        )
        self.assertFalse(os.path.exists(self.worktrees))

    def test_invalid_branch_is_refused(self) -> None:
        self.assertEqual(self._up("../evil", None)[0], 2)
        self.assertFalse(os.path.exists(self.worktrees))


if __name__ == "__main__":
    unittest.main()
