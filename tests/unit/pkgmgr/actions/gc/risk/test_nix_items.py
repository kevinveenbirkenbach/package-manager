from __future__ import annotations

import subprocess
import time
import unittest
from unittest.mock import patch

from pkgmgr.actions.gc.risk.sources import nix_items

DEAD = "/nix/store/aaa-dead-one\n/nix/store/bbb-dead-two\n"
GENERATIONS = (
    "   1   2026-01-01 10:00:00   \n"
    "   2   2026-10-01 10:00:00   (current)\n"
    "   3   2026-11-30 10:00:00   \n"
)
NOW = time.mktime(time.strptime("2026-12-03 10:00:00", "%Y-%m-%d %H:%M:%S"))


class FakeNix:
    def __init__(self, dead: str, generations: str) -> None:
        self.dead = dead
        self.generations = generations
        self.calls: list[list[str]] = []

    def __call__(self, args: list[str]) -> str:
        self.calls.append(args)
        if args == ["nix-store", "--gc", "--print-dead"]:
            return self.dead
        if args[:3] == ["nix-store", "--query", "--size"]:
            return "\n".join("100" if "aaa" in p else "200" for p in args[3:])
        if args == ["nix-env", "--list-generations"]:
            return self.generations
        return ""

    def writes(self) -> list[list[str]]:
        reads = (
            ["nix-store", "--gc", "--print-dead"],
            ["nix-env", "--list-generations"],
        )
        return [
            c
            for c in self.calls
            if c not in reads and c[:3] != ["nix-store", "--query", "--size"]
        ]


class TestNixItems(unittest.TestCase):
    def setUp(self) -> None:
        self.nix = FakeNix(DEAD, GENERATIONS)
        runner = patch.object(nix_items, "_nix", self.nix)
        runner.start()
        self.addCleanup(runner.stop)

    def by_kind(self, items: list[dict]) -> dict[str, list[dict]]:
        kinds: dict[str, list[dict]] = {}
        for entry in items:
            kinds.setdefault(entry["kind"], []).append(entry)
        return kinds

    def test_plan_lists_garbage_old_generations_and_optimise(self) -> None:
        items, warnings = nix_items.nix_items(NOW)

        kinds = self.by_kind(items)
        self.assertEqual(warnings, [])
        self.assertEqual(len(kinds["nix-garbage"]), 1)
        self.assertEqual(kinds["nix-garbage"][0]["risk"], "medium")
        self.assertEqual(kinds["nix-garbage"][0]["size_bytes"], 300)
        self.assertEqual(kinds["nix-garbage"][0]["dead_paths"], 2)
        self.assertEqual(
            [(e["name"], e["risk"]) for e in kinds["nix-generation"]],
            [("generation 1", "medium")],
        )
        self.assertEqual(len(kinds["nix-optimise"]), 1)
        self.assertEqual(kinds["nix-optimise"][0]["risk"], "low")
        self.assertIsNone(kinds["nix-optimise"][0]["size_bytes"])
        self.assertEqual(self.nix.writes(), [])

    def test_current_generation_is_never_offered_even_when_old(self) -> None:
        items, _ = nix_items.nix_items(NOW + 365 * 86400)

        generations = [e["generation"] for e in items if e["kind"] == "nix-generation"]
        self.assertEqual(generations, [1, 3])

    def test_no_dead_paths_yield_no_garbage_item(self) -> None:
        self.nix.dead = ""

        items, _ = nix_items.nix_items(NOW)

        self.assertNotIn("nix-garbage", self.by_kind(items))

    def test_missing_nix_yields_nothing_and_a_warning(self) -> None:
        with patch.object(nix_items, "_nix", side_effect=FileNotFoundError("nix")):
            items, warnings = nix_items.nix_items(NOW)

        self.assertEqual(items, [])
        self.assertEqual(warnings, ["nix unavailable: not installed"])

    def test_failing_nix_yields_nothing_and_a_warning(self) -> None:
        error = subprocess.CalledProcessError(1, ["nix-store"], stderr="boom")
        with patch.object(nix_items, "_nix", side_effect=error):
            items, warnings = nix_items.nix_items(NOW)

        self.assertEqual(items, [])
        self.assertEqual(warnings, ["nix unavailable: nix-store: boom"])

    def test_delete_garbage_collects(self) -> None:
        entry = self.by_kind(nix_items.nix_items(NOW)[0])["nix-garbage"][0]
        self.nix.calls.clear()

        self.assertEqual(nix_items.delete_nix(entry, NOW), "done")
        self.assertEqual(self.nix.calls, [["nix-store", "--gc"]])

    def test_garbage_not_planned_as_medium_is_never_collected(self) -> None:
        entry = self.by_kind(nix_items.nix_items(NOW)[0])["nix-garbage"][0]
        self.nix.calls.clear()

        result = nix_items.delete_nix({**entry, "risk": "low"}, NOW)

        self.assertTrue(result.startswith("skipped: planned low"), result)
        self.assertEqual(self.nix.calls, [])

    def test_delete_generation_removes_exactly_that_generation(self) -> None:
        entry = self.by_kind(nix_items.nix_items(NOW)[0])["nix-generation"][0]
        self.nix.calls.clear()

        self.assertEqual(nix_items.delete_nix(entry, NOW), "done")
        self.assertEqual(self.nix.writes(), [["nix-env", "--delete-generations", "1"]])

    def test_forged_current_generation_is_never_deleted(self) -> None:
        forged = {
            "kind": "nix-generation",
            "name": "generation 2",
            "risk": "medium",
            "generation": 2,
        }

        self.assertEqual(
            nix_items.delete_nix(forged, NOW), "skipped: changed since plan"
        )
        self.assertEqual(self.nix.writes(), [])

    def test_forged_generation_number_is_ignored(self) -> None:
        forged = {
            "kind": "nix-generation",
            "name": "generation 1",
            "risk": "medium",
            "generation": 2,
        }

        nix_items.delete_nix(forged, NOW)

        self.assertEqual(self.nix.writes(), [["nix-env", "--delete-generations", "1"]])

    def test_recent_generation_is_never_deleted(self) -> None:
        forged = {
            "kind": "nix-generation",
            "name": "generation 3",
            "risk": "medium",
            "generation": 3,
        }

        self.assertEqual(
            nix_items.delete_nix(forged, NOW), "skipped: changed since plan"
        )
        self.assertEqual(self.nix.writes(), [])

    def test_generation_gone_since_plan_is_skipped(self) -> None:
        entry = self.by_kind(nix_items.nix_items(NOW)[0])["nix-generation"][0]
        self.nix.generations = GENERATIONS.splitlines(keepends=True)[1]
        self.nix.calls.clear()

        self.assertEqual(
            nix_items.delete_nix(entry, NOW), "skipped: changed since plan"
        )
        self.assertEqual(self.nix.writes(), [])

    def test_delete_optimise_runs_store_optimise(self) -> None:
        entry = self.by_kind(nix_items.nix_items(NOW)[0])["nix-optimise"][0]
        self.nix.calls.clear()

        self.assertEqual(nix_items.delete_nix(entry, NOW), "done")
        self.assertEqual(self.nix.writes()[0][-2:], ["store", "optimise"])

    def test_unreadable_nix_at_delete_raises(self) -> None:
        entry = self.by_kind(nix_items.nix_items(NOW)[0])["nix-generation"][0]

        with (
            patch.object(nix_items, "_nix", side_effect=FileNotFoundError("nix")),
            self.assertRaises(RuntimeError),
        ):
            nix_items.delete_nix(entry, NOW)

    def test_refused_delete_propagates(self) -> None:
        entry = self.by_kind(nix_items.nix_items(NOW)[0])["nix-garbage"][0]
        real = self.nix

        def refuse(args: list[str]) -> str:
            if args == ["nix-store", "--gc"]:
                raise subprocess.CalledProcessError(1, args, stderr="locked")
            return real(args)

        with (
            patch.object(nix_items, "_nix", side_effect=refuse),
            self.assertRaises(subprocess.CalledProcessError),
        ):
            nix_items.delete_nix(entry, NOW)


if __name__ == "__main__":
    unittest.main()
