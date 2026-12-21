from __future__ import annotations

import unittest
from unittest.mock import MagicMock, patch

from pkgmgr.actions.gc.risk import plan, sources
from pkgmgr.actions.gc.risk.levels import HIGH, MEDIUM, item
from tests.unit.pkgmgr.actions.gc.risk.risk_fixture import RiskPlanFixture

BUILD = item("ignored", "/r/build", MEDIUM, "ignored build output")
VOLUME = item("compose-volume", "gone_data", HIGH, "compose project gone")


class TestPicks(RiskPlanFixture, unittest.TestCase):
    extra = (BUILD, VOLUME)

    def run_picked(self, *picks: str) -> tuple[int, dict, MagicMock]:
        self.picks = picks
        deleter = MagicMock(return_value="done")
        with patch.dict(
            sources.DELETERS, {"ignored": deleter, "compose-volume": deleter}
        ):
            code, printed, _ = self.run_gc(level="high")
        return code, printed, deleter

    def test_the_plan_lists_the_extra_sources_with_their_risk(self) -> None:
        code, printed, deleter = self.run_picked()
        self.assertEqual(code, 0)
        self.assertEqual(self.entry(printed, "/r/build")["risk"], MEDIUM)
        self.assertEqual(self.entry(printed, "gone_data")["risk"], HIGH)
        deleter.assert_not_called()

    def test_a_pick_deletes_exactly_that_medium_item(self) -> None:
        code, printed, deleter = self.run_picked("ignored:/r/build")
        self.assertEqual(code, 0)
        self.assertEqual(self.entry(printed, "/r/build")["result"], "done")
        self.assertIsNone(self.entry(printed, "gone_data")["result"])
        self.assertEqual(
            [call.args[0]["name"] for call in deleter.call_args_list], ["/r/build"]
        )

    def test_a_pick_of_a_high_item_is_refused_and_stops_every_delete(self) -> None:
        code, printed, deleter = self.run_picked(
            "compose-volume:gone_data", "ignored:/r/build"
        )
        self.assertEqual(code, 2)
        self.assertEqual(self.entry(printed, "gone_data")["result"], plan.PICK_HIGH)
        self.assertIsNone(self.entry(printed, "/r/build")["result"])
        self.assertIn(
            "Refusing: pick compose-volume:gone_data is planned high; --pick "
            "removes only low and medium items, nothing was removed",
            printed["warnings"],
        )
        deleter.assert_not_called()

    def test_a_pick_outside_the_plan_fails_the_run(self) -> None:
        code, printed, deleter = self.run_picked("ignored:/r/nope")
        self.assertEqual(code, 1)
        self.assertIn(
            "failed: pick ignored:/r/nope is not in the plan", printed["warnings"]
        )
        deleter.assert_not_called()

    def test_one_unknown_pick_stops_every_delete_of_the_run(self) -> None:
        code, printed, deleter = self.run_picked("ignored:/r/build", "ignored:/r/nope")
        self.assertEqual(code, 1)
        self.assertIsNone(self.entry(printed, "/r/build")["result"])
        deleter.assert_not_called()

    def test_a_picked_item_above_the_shown_risk_still_shows_its_result(self) -> None:
        self.picks = ("ignored:/r/build",)
        deleter = MagicMock(return_value="done")
        with patch.dict(sources.DELETERS, {"ignored": deleter}):
            code, printed, _ = self.run_gc(level="low")
        self.assertEqual(code, 0)
        self.assertEqual(self.entry(printed, "/r/build")["result"], "done")


class TestApplyLowLeavesMedium(RiskPlanFixture, unittest.TestCase):
    extra = (BUILD,)

    def test_apply_low_never_touches_a_medium_extra_item(self) -> None:
        deleter = MagicMock(return_value="done")
        with patch.dict(sources.DELETERS, {"ignored": deleter}):
            self.run_gc(level="low", apply=True)
        deleter.assert_not_called()


if __name__ == "__main__":
    unittest.main()
