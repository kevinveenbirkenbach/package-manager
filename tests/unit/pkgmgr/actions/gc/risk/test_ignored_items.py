from __future__ import annotations

import os
import unittest
from unittest.mock import patch

from pkgmgr.actions.gc.risk import tmp_items
from pkgmgr.actions.gc.risk.sources import ignored_items
from tests.support.git_sandbox import git, isolated_root

GITIGNORE = "build/\n__pycache__/\n.env\n.env.*\nkeys/\n.worktrees/\n*.o\n"
TRACKED = ("init.txt", "src/m.py", "config/settings.txt", "pkg/a.txt")
IGNORED = (
    "build/app.o",
    "src/__pycache__/m.cpython-311.pyc",
    ".env",
    "config/.env.local",
    "keys/server.pem",
    "pkg/build/secret.txt",
)
SECRETS = (".env", "config/.env.local", "keys/server.pem", "keys", "pkg/build")


def sample(pattern: str) -> str:
    return pattern.replace("*", "x")


def write(path: str, text: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


class TestIgnoredItems(unittest.TestCase):
    def setUp(self) -> None:
        root = isolated_root(self, {})
        self.repo = os.path.join(root, "repo")
        git(root, "init", "-b", "main", self.repo)
        write(os.path.join(self.repo, ".gitignore"), GITIGNORE)
        for name in TRACKED:
            write(os.path.join(self.repo, name), "x")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-m", "init")
        for name in IGNORED:
            write(os.path.join(self.repo, name), "SECRET=1")
        self.tree = os.path.join(self.repo, ".worktrees", "wt")
        git(self.repo, "worktree", "add", "-b", "wt", self.tree)
        write(os.path.join(self.tree, "build", "out.o"), "x")

    def path(self, relative: str) -> str:
        return os.path.join(self.repo, relative)

    def forged(self, path: str, tree: str | None = None) -> dict:
        return {
            "kind": "ignored",
            "name": path,
            "risk": "medium",
            "repo": self.repo,
            "worktree": tree or self.repo,
        }

    def ignore(self, line: str) -> None:
        with open(self.path(".gitignore"), "a", encoding="utf-8") as fh:
            fh.write(line + "\n")

    def assert_kept(self, path: str, note: str) -> None:
        items, warnings = ignored_items.ignored_items([self.repo])
        self.assertNotIn(path, {e["name"] for e in items})
        self.assertIn(f"{self.repo}: 1 ignored paths {note}", warnings)
        result = ignored_items.delete_ignored(self.forged(path))
        self.assertTrue(result.startswith("skipped: is or holds a"), result)
        self.assertTrue(os.path.isdir(path))

    def test_bare_repository_under_an_ignored_path_is_kept(self) -> None:
        self.ignore("data/")
        mirror = self.path("data/mirror.git")
        git(self.repo, "init", "--bare", mirror)
        self.assert_kept(self.path("data"), ignored_items.KEPT_NOTES["checkout"])
        self.assertTrue(os.path.isfile(os.path.join(mirror, "HEAD")))

    def test_mount_point_under_an_ignored_path_is_kept(self) -> None:
        self.ignore("mnt/")
        mounted = self.path("mnt/share")
        write(os.path.join(mounted, "data.bin"), "x")
        table = os.path.join(os.path.dirname(self.repo), "mountinfo")
        write(table, f"1 0 0:1 / / rw - ext4 /dev/root rw\n2 1 0:2 / {mounted} rw\n")
        with patch.object(tmp_items, "MOUNTINFO", table):
            self.assert_kept(self.path("mnt"), ignored_items.KEPT_NOTES["mount"])
        self.assertTrue(os.path.isfile(os.path.join(mounted, "data.bin")))

    def test_forged_linked_worktree_is_never_scanned(self) -> None:
        foreign = os.path.join(os.path.dirname(self.repo), "foreign")
        git(self.repo, "init", "-b", "main", foreign)
        write(os.path.join(foreign, ".gitignore"), "out/\n")
        write(os.path.join(foreign, "out", "data.o"), "x")
        gitdir = os.path.join(self.repo, ".git", "worktrees", "wt", "gitdir")
        write(gitdir, os.path.join(foreign, ".git") + "\n")
        self.assertIn(foreign, git(self.repo, "worktree", "list"))

        items, _ = ignored_items.ignored_items([self.repo])

        out = os.path.join(foreign, "out")
        self.assertFalse(any(e["name"].startswith(foreign) for e in items))
        result = ignored_items.delete_ignored(self.forged(out, tree=foreign))
        self.assertEqual(result, "skipped: no verified worktree of its repository")
        self.assertTrue(os.path.isfile(os.path.join(out, "data.o")))

    def test_build_output_is_offered_in_every_worktree(self) -> None:
        items, _ = ignored_items.ignored_items([self.repo])

        self.assertEqual(
            sorted(e["name"] for e in items),
            sorted(
                [
                    self.path("build"),
                    self.path("src/__pycache__"),
                    os.path.join(self.tree, "build"),
                ]
            ),
        )
        self.assertEqual({e["risk"] for e in items}, {"medium"})
        self.assertTrue(all(e["size_bytes"] > 0 for e in items))

    def test_secrets_are_never_offered_and_counted(self) -> None:
        items, warnings = ignored_items.ignored_items([self.repo])

        names = {e["name"] for e in items}
        for secret in SECRETS:
            self.assertNotIn(self.path(secret), names, secret)
        self.assertFalse(any("secret" in n or ".env" in n for n in names))
        self.assertIn(f"{self.repo}: 4 ignored paths kept as secrets", warnings)

    def test_directory_holding_a_worktree_is_never_offered(self) -> None:
        items, _ = ignored_items.ignored_items([self.repo])

        self.assertNotIn(self.path(".worktrees"), {e["name"] for e in items})
        result = ignored_items.delete_ignored(self.forged(self.path(".worktrees")))
        self.assertTrue(result.startswith("skipped"), result)
        self.assertTrue(os.path.isdir(self.tree))

    def test_forged_secret_entries_are_never_deleted(self) -> None:
        for secret in SECRETS:
            result = ignored_items.delete_ignored(self.forged(self.path(secret)))

            self.assertTrue(result.startswith("skipped"), f"{secret}: {result}")
            self.assertTrue(os.path.lexists(self.path(secret)), secret)
        self.assertTrue(os.path.isfile(self.path("pkg/build/secret.txt")))

    def test_forged_tracked_or_outside_entries_are_skipped(self) -> None:
        tracked = ignored_items.delete_ignored(self.forged(self.path("init.txt")))
        outside = ignored_items.delete_ignored(
            self.forged(self.path("build"), tree=self.path("src"))
        )
        escape = ignored_items.delete_ignored(
            self.forged(os.path.dirname(self.repo), tree=self.repo)
        )

        self.assertEqual(tracked, "skipped: no longer ignored")
        self.assertTrue(outside.startswith("skipped"), outside)
        self.assertEqual(escape, "skipped: outside its worktree")
        self.assertTrue(os.path.isfile(self.path("init.txt")))
        self.assertTrue(os.path.isdir(self.path("build")))

    def test_offered_items_are_deleted(self) -> None:
        items, _ = ignored_items.ignored_items([self.repo])

        results = {e["name"]: ignored_items.delete_ignored(e) for e in items}

        self.assertEqual(set(results.values()), {"done"})
        self.assertFalse(os.path.exists(self.path("build")))
        self.assertFalse(os.path.exists(self.path("src/__pycache__")))
        self.assertFalse(os.path.exists(os.path.join(self.tree, "build")))
        for name in (*TRACKED, *IGNORED[2:]):
            self.assertTrue(os.path.isfile(self.path(name)), name)

    def test_secret_added_after_plan_blocks_the_delete(self) -> None:
        items, _ = ignored_items.ignored_items([self.repo])
        build = next(e for e in items if e["name"] == self.path("build"))
        write(self.path("build/id_rsa"), "x")

        result = ignored_items.delete_ignored(build)

        self.assertTrue(result.startswith("skipped"), result)
        self.assertTrue(os.path.isfile(self.path("build/app.o")))

    def test_every_secret_and_state_pattern_is_never_offered_nor_deleted(
        self,
    ) -> None:
        self.ignore("config/*")
        patterns = (*ignored_items.SECRET_PATTERNS, *ignored_items.STATE_PATTERNS)
        samples = sorted({sample(pattern) for pattern in patterns})
        for name in samples:
            write(self.path(f"config/{name}"), "x")
        write(self.path("config/plain.o"), "x")
        write(self.path(f"config/deep/sub/{samples[0]}"), "x")

        items, _ = ignored_items.ignored_items([self.repo])

        names = {e["name"] for e in items}
        self.assertIn(self.path("config/plain.o"), names)
        for name in (*samples, "deep"):
            path = self.path(f"config/{name}")
            self.assertNotIn(path, names, name)
            result = ignored_items.delete_ignored(self.forged(path))
            self.assertTrue(result.startswith("skipped"), f"{name}: {result}")
            self.assertTrue(os.path.lexists(path), name)

    def test_tool_state_under_an_ignored_path_is_kept(self) -> None:
        self.ignore(".state/")
        write(self.path(".state/queue.json"), "x")
        items, _ = ignored_items.ignored_items([self.repo])
        self.assertNotIn(self.path(".state"), {e["name"] for e in items})
        self.assert_kept(self.path(".state"), ignored_items.KEPT_NOTES["state"])

    def test_paths_ignored_only_outside_the_gitignore_files_are_kept(self) -> None:
        exclude = os.path.join(self.repo, ".git", "info", "exclude")
        with open(exclude, "a", encoding="utf-8") as fh:
            fh.write("notes.txt\n")
        excludes_file = os.path.join(os.path.dirname(self.repo), "global-ignore")
        write(excludes_file, "*.local\n")
        git(self.repo, "config", "core.excludesFile", excludes_file)
        personal = ("notes.txt", "draft.local")
        for name in personal:
            write(self.path(name), "x")

        items, warnings = ignored_items.ignored_items([self.repo])

        names = {e["name"] for e in items}
        for name in personal:
            self.assertNotIn(self.path(name), names)
            result = ignored_items.delete_ignored(self.forged(self.path(name)))
            self.assertEqual(result, "skipped: no longer ignored")
            self.assertTrue(os.path.isfile(self.path(name)))
        note = ignored_items.KEPT_NOTES["excluded"]
        self.assertIn(f"{self.repo}: 2 ignored paths {note}", warnings)

    def test_parent_swapped_for_a_symlink_after_the_checks_deletes_nothing(
        self,
    ) -> None:
        write(self.path("pkg/out.o"), "x")
        outside = os.path.join(os.path.dirname(self.repo), "outside")
        victim = os.path.join(outside, "out.o")
        write(victim, "x")
        items, _ = ignored_items.ignored_items([self.repo])
        entry = next(e for e in items if e["name"] == self.path("pkg/out.o"))
        checked = ignored_items._still_ignored

        def swap(tree: str, relative: str) -> bool:
            still = checked(tree, relative)
            os.rename(self.path("pkg"), self.path("pkg.moved"))
            os.symlink(outside, self.path("pkg"))
            return still

        with (
            patch.object(ignored_items, "_still_ignored", swap),
            self.assertRaises(OSError),
        ):
            ignored_items.delete_ignored(entry)

        self.assertTrue(os.path.isfile(victim))

    def test_ignored_symlink_is_removed_and_its_target_kept(self) -> None:
        target = os.path.join(os.path.dirname(self.repo), "store-path")
        write(os.path.join(target, "bin"), "x")
        self.ignore("result")
        os.symlink(target, self.path("result"))
        items, _ = ignored_items.ignored_items([self.repo])
        entry = next(e for e in items if e["name"] == self.path("result"))

        self.assertEqual(ignored_items.delete_ignored(entry), "done")

        self.assertFalse(os.path.lexists(self.path("result")))
        self.assertTrue(os.path.isfile(os.path.join(target, "bin")))

    def test_secret_patterns_match_case_insensitively(self) -> None:
        for name in ("Server.PEM", "MY_SECRET.txt", "prod.ENV", "ID_ED25519.pub"):
            self.assertTrue(ignored_items.is_secret(name), name)

    def test_common_credential_files_are_secrets(self) -> None:
        for name in (
            "serviceAccountKey.json",
            "AuthKey_AB12CD34.p8",
            "keys.txt",
            ".s3cfg",
            "rclone.conf",
            ".yarnrc.yml",
        ):
            self.assertTrue(ignored_items.is_secret(name), name)
        for name in ("build", "app.o", "__pycache__", "environment.txt"):
            self.assertFalse(ignored_items.is_secret(name), name)


if __name__ == "__main__":
    unittest.main()
