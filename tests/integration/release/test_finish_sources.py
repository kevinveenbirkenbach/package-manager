from __future__ import annotations

import os
import unittest
from pathlib import Path

from tests.integration.release._case import (
    PYPROJECT,
    TAGGED,
    TEXT,
    PullRequestCase,
    git,
)

LATEST = "refs/tags/latest^{commit}"
CARGO = '[package]\nname = "proj"\nversion = "{}"\n'
FLAKE = '{{ version = "{}"; }}\n'
PINNED = """{{
  dependency = build {{ pname = "dependency"; version = "0.4.2"; }};
  app = build {{ pname = "proj"; version = "{}"; }};
}}
"""
CLEAR_SCREEN = "\x1b[2J"


class FinishSourcesTests(PullRequestCase):
    def _merge_files(self, files: dict[str, str]) -> str:
        git(self.repo, "switch", "-q", "feat")
        for name, text in files.items():
            Path(self.repo, name).write_text(text, encoding="utf-8")
        git(self.repo, "add", *files)
        self.commit()
        return self.merge()

    def _after_the_push(self, command: str) -> None:
        hook = Path(self.canonical, "hooks", "post-update")
        hook.parent.mkdir(exist_ok=True)
        hook.write_text(f"#!/bin/sh\n{command}\n", encoding="utf-8")
        hook.chmod(0o700)

    def _changelog(self) -> str:
        return Path(self.repo, "CHANGELOG.md").read_text(encoding="utf-8")

    def _text_of_the_tag(self) -> str:
        return git(self.repo, "tag", "--list", "--format=%(contents)", "v0.0.1")

    def test_two_entries_of_the_same_version_are_joined_first(self) -> None:
        self.assertEqual(self.prepare()[0], 0)
        prepared = self._changelog()
        self._merge_files({"CHANGELOG.md": f"{prepared}\n## [0.0.1]\n\nOther\n"})

        code, out = self.finish()

        self.assertEqual(code, 1, out)
        self.assertIn("the versions 0.0.1, 0.0.1", out)
        self.assert_not_released()

        joined = self._merge_files({"CHANGELOG.md": f"{prepared}\nOther\n"})
        code, out = self.finish()

        self.assertEqual((code, self._tip(self.canonical, TAGGED)), (0, joined), out)
        self.assertEqual(self._text_of_the_tag(), f"{TEXT}\n\nOther")

    def test_the_merge_that_completed_the_entry_gets_the_tag(self) -> None:
        first = self.merge_prepared()
        git(self.repo, "switch", "-q", "feat")
        text = f"{self._changelog()}\nOther\n"
        completed = self._merge_files({"CHANGELOG.md": text, "init.txt": "other"})
        self._merge_files({"init.txt": "later"})

        code, out = self.finish()

        self.assertEqual((code, self._tip(self.canonical, TAGGED)), (1, completed), out)
        self.assertIn(first[:10], out)
        self.assertIn("1 newer commit(s)", out)
        self.assertEqual(self._text_of_the_tag(), f"{TEXT}\n\nOther")

    def test_a_changelog_that_cannot_be_read_can_be_corrected(self) -> None:
        self.assertEqual(self.prepare()[0], 0)
        text = f"{self._changelog()}\nFür alle\n"
        Path(self.repo, "CHANGELOG.md").write_bytes(text.encode("latin-1"))
        git(self.repo, "add", "CHANGELOG.md")
        self.commit()
        self.merge()

        code, out = self.finish()

        self.assertEqual(code, 1, out)
        self.assertIn("CHANGELOG.md cannot be read", out)

        corrected = self._merge_files({"CHANGELOG.md": text})
        code, out = self.finish()

        tagged = self._tip(self.canonical, TAGGED)
        self.assertEqual((code, tagged), (0, corrected), out)

    def test_a_version_tagged_by_hand_is_finished(self) -> None:
        self.assertEqual(self.prepare()[0], 0)
        merge = self._merge_files({"Cargo.toml": CARGO.format("0.0.0")})
        git(self.canonical, "tag", "-a", "-m", "by hand", "v0.0.1", merge)

        code, out = self.finish("--expect-tree", "0" * 40)

        self.assertEqual((code, self._tip(self.canonical, LATEST)), (1, ""), out)

        code, out = self.finish()

        self.assertEqual((code, self._tip(self.canonical, LATEST)), (0, merge), out)
        self.assertEqual(self.uploads, ["main"])

    def test_a_tag_that_marks_another_version_is_not_finished(self) -> None:
        self.assertEqual(self.prepare()[0], 0)
        other = PYPROJECT.replace("0.0.0", "0.0.9")
        merge = self._merge_files({"pyproject.toml": other})
        for commit, reason in (
            (merge, "pyproject.toml 0.0.9"),
            (self.init, "does not name the version"),
        ):
            with self.subTest(reason=reason):
                git(self.canonical, "tag", "-f", "-a", "-m", "hand", "v0.0.1", commit)

                code, out = self.finish()

                self.assertEqual((code, self.uploads), (1, []), out)
                self.assertIn("marks the wrong commit", out)
                self.assertIn(reason, out)
                self.assertEqual(self._tip(self.canonical, LATEST), "")

    def test_every_file_that_names_a_version_has_to_agree(self) -> None:
        self.assertEqual(self.prepare()[0], 0)
        self._merge_files(
            {
                "Cargo.toml": CARGO.format("0.0.1-rc.1"),
                "flake.nix": FLAKE.format("0.0.0"),
                "für.spec": "Version: 0.0.0\n",
            }
        )

        code, out = self.finish()

        self.assertEqual(code, 1, out)
        for named in ("Cargo.toml 0.0.1-rc.1", "flake.nix 0.0.0", "spec 0.0.0"):
            self.assertIn(named, out)
        self.assert_not_released()

        new = {
            "Cargo.toml": CARGO.format("0.0.1"),
            "flake.nix": FLAKE.format("0.0.1"),
            "für.spec": "Version: 0.0.1\n",
        }
        corrected = self._merge_files(new)
        code, out = self.finish()

        tagged = self._tip(self.canonical, TAGGED)
        self.assertEqual((code, tagged), (0, corrected), out)

    def test_a_pinned_dependency_does_not_hold_the_release_back(self) -> None:
        self.assertEqual(self.prepare()[0], 0)
        merge = self._merge_files({"flake.nix": PINNED.format("0.0.1")})

        code, out = self.finish()

        self.assertEqual((code, self._tip(self.canonical, TAGGED)), (0, merge), out)

    def test_a_packaging_file_counts_where_it_was_in_that_commit(self) -> None:
        self.assertEqual(self.prepare()[0], 0)
        git(self.repo, "config", "core.quotePath", "false")
        latin = os.fsdecode(b"f\xfcr.txt")
        self._merge_files({"PKGBUILD": "pkgver=0.0.0\npkgrel=1\n", latin: "all"})
        git(self.repo, "switch", "-q", "feat")
        Path(self.repo, "packaging", "arch").mkdir(parents=True)
        moved = "packaging/arch/PKGBUILD"
        git(self.repo, "mv", "PKGBUILD", moved)
        corrected = self._merge_files({moved: "pkgver=0.0.1\npkgrel=1\n"})

        code, out = self.finish()

        tagged = self._tip(self.canonical, TAGGED)
        self.assertEqual((code, tagged), (0, corrected), out)

    def test_words_of_the_repository_do_not_steer_the_terminal(self) -> None:
        self.assertEqual(self.prepare()[0], 0)
        text = f"{self._changelog()}{CLEAR_SCREEN}\n"
        hostile = PYPROJECT.replace("0.0.0", "0.0.1\\u001b[2J")
        valid = PYPROJECT.replace("0.0.0", "0.0.1")
        for files, words in (
            ({"pyproject.toml": hostile}, "pyproject.toml 0.0.1"),
            ({"pyproject.toml": valid, "CHANGELOG.md": text}, f"-m {TEXT}"),
        ):
            with self.subTest(words=words):
                self._merge_files(files)
                git(self.repo, "pull", "-q", "--ff-only")

                _code, out = self.finish("--preview")

                self.assertIn(words, out)
                self.assertNotIn(CLEAR_SCREEN, out)

    def test_only_the_tags_of_the_server_decide_what_is_latest(self) -> None:
        merge = self.merge_prepared()
        git(self.repo, "tag", "-a", "-m", "only here", "v9.0.0", self.init)
        git(self.repo, "tag", "main", self.init)
        git(self.canonical, "tag", "odd\u2028name", merge)

        code, out = self.finish()

        self.assertEqual((code, self._tip(self.canonical, LATEST)), (0, merge), out)

    def test_latest_is_left_to_a_version_that_came_out_meanwhile(self) -> None:
        self.merge_prepared()
        self._after_the_push("git tag v0.0.2 v0.0.1")

        code, out = self.finish()

        self.assertEqual((code, self._tip(self.canonical, LATEST)), (0, ""), out)
        self.assertIn("Skipping 'latest' update", out)

    def test_a_server_that_goes_away_after_the_push_does_not_stop_the_upload(
        self,
    ) -> None:
        self.merge_prepared()
        self._after_the_push("mv HEAD gone")

        code, out = self.finish()

        self.assertEqual((code, self.uploads), (0, ["main"]), out)
        self.assertIn("The release itself is done", out)
        self.assertIn("refs/tags/latest", out)

    def test_a_preview_does_not_judge_a_commit_that_is_not_here(self) -> None:
        self.merge_prepared()
        git(self.repo, "pull", "-q", "--ff-only")
        tree = f"{self._tip(self.canonical)}^{{tree}}"
        other = git(self.canonical, "commit-tree", tree, "-m", "a squash")
        git(self.canonical, "tag", "-a", "-m", "branch", "v0.0.1", other)

        code, out = self.finish("--preview")

        self.assertEqual(code, 1, out)
        self.assertIn(f"git -C {self.repo} fetch --tags", out)

        code, out = self.finish()

        self.assertEqual(self._tip(self.canonical, LATEST), other, out)

    def test_a_main_without_an_upstream_gets_the_tag_of_the_server(self) -> None:
        merge = self.merge_prepared()
        git(self.repo, "pull", "-q", "--ff-only", "--no-tags")
        git(self.repo, "branch", "--unset-upstream", "main")
        git(self.canonical, "tag", "-a", "-m", "first try", "v0.0.1", merge)
        tag = git(self.canonical, "rev-parse", "v0.0.1")

        code, out = self.finish()

        self.assertEqual((code, self._tip(self.canonical, LATEST)), (0, merge), out)
        for place in (self.repo, self.canonical):
            self.assertEqual(git(place, "rev-parse", "v0.0.1"), tag)


if __name__ == "__main__":
    unittest.main()
