from __future__ import annotations

import os
import tempfile
import unittest
from unittest.mock import patch

from pkgmgr.actions.gc.risk.sources import compose_items
from tests.support.programs import needs_normal_user
from tests.unit.pkgmgr.actions.gc.risk.risk_fixture import (
    FakeComposeDocker,
    compose_container,
    labelled,
    start,
)

GONE_IMAGE = "sha256:" + "a" * 64
SHARED_IMAGE = "sha256:" + "b" * 64
LIVE_IMAGE = "sha256:" + "c" * 64


def no_real_process(*args, **_kwargs):
    raise AssertionError(f"real process started: {args}")


class ComposeItemsTest(unittest.TestCase):
    def setUp(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.live_dir = scratch.name
        self.gone_dir = os.path.join(scratch.name, "removed-checkout")
        self.docker = FakeComposeDocker(
            {"container": [], "network": [], "volume": [], "image": []}
        )
        start(self, patch.object(compose_items, "_docker", side_effect=self.docker))
        start(self, patch("subprocess.run", side_effect=no_real_process))

    def orphan(self) -> None:
        self.docker.objects["container"].append(
            compose_container("c-gone", "gone", self.gone_dir, GONE_IMAGE)
        )
        self.docker.objects["network"].append(labelled("Id", "n-gone", "gone"))
        self.docker.objects["volume"].append(labelled("Name", "gone_data", "gone"))
        self.docker.objects["image"].append({"Id": GONE_IMAGE, "Size": 1234})

    def risks(self, entries: list[dict]) -> dict[str, tuple[str, str]]:
        return {e["name"]: (e["kind"], e["risk"]) for e in entries}

    def test_orphaned_project_yields_four_kinds_with_their_risks(self) -> None:
        self.orphan()
        entries, warnings = compose_items.compose_items()
        self.assertEqual(warnings, [])
        self.assertEqual(
            self.risks(entries),
            {
                "c-gone": ("compose-container", "medium"),
                "n-gone": ("compose-network", "medium"),
                GONE_IMAGE: ("compose-image", "medium"),
                "gone_data": ("compose-volume", "high"),
            },
        )
        image = next(e for e in entries if e["kind"] == "compose-image")
        self.assertEqual(image["size_bytes"], 1234)
        self.assertEqual(image["compose_project"], "gone")
        self.assertEqual(image["working_dir"], self.gone_dir)
        self.assertIn(f"working_dir {self.gone_dir} is gone", image["reason"])
        self.assertEqual(self.docker.removals(), [])

    def test_live_project_and_unlabelled_project_yield_nothing(self) -> None:
        self.docker.objects["container"] += [
            compose_container("c-live", "live", self.live_dir, LIVE_IMAGE),
            compose_container("c-bare", "bare", None, LIVE_IMAGE),
        ]
        self.docker.objects["network"].append(labelled("Id", "n-live", "live"))
        self.docker.objects["volume"] += [
            labelled("Name", "live_data", "live"),
            labelled("Name", "bare_data", "bare"),
        ]
        self.docker.objects["image"].append({"Id": LIVE_IMAGE, "Size": 1})
        self.assertEqual(compose_items.compose_items(), ([], []))

    def test_image_shared_with_live_project_is_not_offered(self) -> None:
        self.orphan()
        self.docker.objects["container"] += [
            compose_container("c-gone-2", "gone", self.gone_dir, SHARED_IMAGE),
            compose_container("c-live", "live", self.live_dir, SHARED_IMAGE),
        ]
        self.docker.objects["image"].append({"Id": SHARED_IMAGE, "Size": 9})
        entries, _ = compose_items.compose_items()
        images = [e["name"] for e in entries if e["kind"] == "compose-image"]
        self.assertEqual(images, [GONE_IMAGE])
        self.assertNotIn("c-live", self.risks(entries))

    def test_delete_skips_when_working_dir_reappeared(self) -> None:
        self.orphan()
        entries, _ = compose_items.compose_items()
        os.makedirs(self.gone_dir)
        results = [compose_items.delete_compose(e) for e in entries]
        self.assertTrue(all(r.startswith("skipped: working_dir") for r in results))
        self.assertEqual(self.docker.removals(), [])

    def test_delete_removes_every_kind_while_project_stays_gone(self) -> None:
        self.orphan()
        entries, _ = compose_items.compose_items()
        results = [compose_items.delete_compose(e) for e in entries]
        self.assertEqual(results, ["done"] * 4)
        self.assertEqual(
            self.docker.removals(),
            [
                ["container", "rm", "c-gone"],
                ["network", "rm", "n-gone"],
                ["image", "rm", GONE_IMAGE],
                ["volume", "rm", "gone_data"],
            ],
        )

    def test_delete_skips_image_a_live_container_started_using(self) -> None:
        self.orphan()
        entries, _ = compose_items.compose_items()
        image = next(e for e in entries if e["kind"] == "compose-image")
        self.docker.objects["container"].append(
            compose_container("c-live", "live", self.live_dir, GONE_IMAGE)
        )
        self.assertEqual(
            compose_items.delete_compose(image),
            "skipped: image is used by a live container",
        )
        self.assertEqual(self.docker.removals(), [])

    @needs_normal_user
    def test_unreadable_working_dir_counts_as_live(self) -> None:
        sealed = os.path.join(self.live_dir, "sealed")
        self.gone_dir = os.path.join(sealed, "checkout")
        os.makedirs(self.gone_dir)
        os.chmod(sealed, 0)
        self.addCleanup(os.chmod, sealed, 0o700)
        self.orphan()
        forged = {
            "kind": "compose-container",
            "name": "c-gone",
            "compose_project": "gone",
            "working_dir": self.gone_dir,
        }

        self.assertEqual(compose_items.compose_items(), ([], []))
        self.assertTrue(compose_items.delete_compose(forged).startswith("skipped"))
        self.assertEqual(self.docker.removals(), [])

    def test_missing_docker_is_a_warning(self) -> None:
        with patch.object(compose_items, "_docker", side_effect=FileNotFoundError):
            self.assertEqual(
                compose_items.compose_items(),
                ([], ["docker unavailable: not installed"]),
            )


if __name__ == "__main__":
    unittest.main()
