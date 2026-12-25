from __future__ import annotations

import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

from pkgmgr.actions.branch.sweep.holds import losses
from pkgmgr.actions.branch.sweep.holds.losses import Loss
from pkgmgr.actions.repository.guards import answer
from pkgmgr.actions.repository.guards.survey import Looked, Place

FILES = [
    Loss(losses.CHANGED, "a.txt", "a.txt"),
    Loss(losses.CHANGED, "b.txt", "b.txt"),
    Loss(losses.NEW, "c.txt", "c.txt"),
]
STASH = Loss(losses.STASH, None, "stashed changes")
MOUNT = Loss(losses.MOUNT, "/work/demo/data", "/work/demo/data is a mount point")
UNKNOWN = Loss("unheard of", "a.txt", "a.txt")
SUBMODULE = Loss(losses.SUBMODULES, "lib", "lib")
CLOSED = Loss(losses.CLOSED, "data", "data cannot be read")
BROKEN = Loss(losses.UNREADABLE, None, "it is no git repository")


def looked(name: str, *found: Loss) -> Looked:
    directory = f"/work/{name}"
    place = Place(directory, None, False, list(found))
    return Looked(f"host/me/{name}", name, directory, True, [place])


def absent(name: str) -> Looked:
    return Looked(f"host/me/{name}", name, f"/work/{name}", False, [])


class TestText(unittest.TestCase):
    def _lines(self, *repos: Looked) -> list[str]:
        return answer.as_text(list(repos)).splitlines()

    def test_one_line_names_every_kind_of_one_place(self) -> None:
        self.assertEqual(
            self._lines(looked("demo", *FILES, STASH, CLOSED))[0],
            "demo  a.txt, b.txt are changed; c.txt is new; stashed changes; "
            "data cannot be read",
        )

    def test_the_names_are_aligned_and_a_worktree_is_named_below(self) -> None:
        place = Place("/work/two", "feature/two", False, [STASH])
        demo = Looked("host/me/demo", "demo", "/work/demo", True, [place])
        self.assertEqual(
            self._lines(demo, looked("longer", STASH))[:3],
            [
                "demo    stashed changes",
                "        in the worktree feature/two",
                "longer  stashed changes",
            ],
        )

    def test_what_only_delete_stops_for_is_clean(self) -> None:
        repo = looked("demo", MOUNT)
        self.assertEqual((repo.state, repo.unchecked), ("clean", []))
        self.assertEqual(self._lines(repo)[0], "Looked at 1 repository.")

    def test_the_counts_add_up(self) -> None:
        lines = self._lines(
            looked("one", STASH),
            looked("two", STASH, BROKEN),
            looked("three", SUBMODULE),
            absent("four"),
        )
        self.assertEqual(
            lines[3:8],
            [
                "Looked at 3 repositories.",
                "1 holds work that is only here.",
                "1 could not be checked completely.",
                "1 is clean. 1 is not cloned.",
                "Not checked: tags, submodules (three),",
            ],
        )

    def test_without_a_repository_it_looked_at_none(self) -> None:
        lines = self._lines(absent("one"))
        self.assertEqual(lines[0], "Looked at 0 repositories.")
        self.assertEqual(lines[2], "0 are clean. 1 is not cloned.")

    def test_words_that_are_not_fit_for_a_terminal_are_escaped(self) -> None:
        raw = Loss(losses.UNREADABLE, None, "fatal: \x1b[31m")
        self.assertIn("unreadable: fatal: \\x1b[31m", self._lines(looked("a", raw))[0])

    def test_a_kind_without_words_is_no_clean_repository(self) -> None:
        repo = looked("demo", UNKNOWN)
        self.assertEqual(repo.state, "unsaved")
        for form in (answer.as_text, answer.as_json):
            with self.assertRaises(ValueError):
                form([repo])


class TestJson(unittest.TestCase):
    def _entry(self, repo: Looked) -> dict:
        return json.loads(answer.as_json([repo]))["repositories"][0]

    def test_a_clean_repository_has_no_place_and_no_reason(self) -> None:
        self.assertEqual(
            self._entry(looked("demo", MOUNT, SUBMODULE)),
            {
                "identifier": "host/me/demo",
                "directory": "/work/demo",
                "state": "clean",
                "places": [],
                "unchecked": ["submodules"],
            },
        )

    def test_the_kinds_and_names_of_one_place(self) -> None:
        self.assertEqual(
            self._entry(looked("demo", *FILES, STASH))["places"],
            [
                {
                    "directory": "/work/demo",
                    "losses": [
                        {"kind": "files", "names": ["a.txt", "b.txt", "c.txt"]},
                        {"kind": "stash", "names": []},
                    ],
                }
            ],
        )

    def test_work_beside_something_unreadable_is_still_listed(self) -> None:
        entry = self._entry(looked("demo", STASH, CLOSED))
        self.assertEqual(entry["state"], "unreadable")
        self.assertEqual(entry["reason"], "data cannot be read")
        self.assertEqual(entry["places"][0]["losses"][0]["kind"], "stash")


class TestExitCode(unittest.TestCase):
    def _code(self, *repos: Looked, named: bool = False) -> int | str | None:
        with (
            patch.object(answer, "survey", return_value=list(repos)),
            redirect_stdout(io.StringIO()),
            redirect_stderr(io.StringIO()),
        ):
            try:
                answer.show_unsaved([], "", [], named=named, json_wanted=False)
            except SystemExit as exc:
                return exc.code
        return 0

    def test_a_1_wins_over_a_3(self) -> None:
        clean, work = looked("clean"), looked("work", STASH)
        broken, away = looked("broken", BROKEN), absent("away")
        self.assertEqual(self._code(clean, away), 0)
        self.assertEqual(self._code(clean, work, away), 3)
        self.assertEqual(self._code(clean, work, broken), 1)
        self.assertEqual(self._code(work, away, named=True), 1)


if __name__ == "__main__":
    unittest.main()
