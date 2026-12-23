from __future__ import annotations

import io
import unittest
from contextlib import redirect_stderr
from types import SimpleNamespace
from unittest.mock import patch

from pkgmgr.actions.branch import gc
from pkgmgr.actions.branch.sweep import probes

STACK = ["compose-down:app", "docker-prune", "worktree"]


class TestFinishPrune(unittest.TestCase):
    def _finish(
        self, result: str, actions: list[str], refused: str | None = None
    ) -> list[list[str]]:
        ran = SimpleNamespace(
            repo="/srv/ran",
            refused=None,
            items=[SimpleNamespace(result=result, actions=actions)],
        )
        other = SimpleNamespace(repo="/srv/other", refused=refused, items=[])
        with (
            patch.object(probes, "_docker", return_value="") as docker,
            redirect_stderr(io.StringIO()),
        ):
            gc._finish([ran, other])
        return [call.args[0] for call in docker.call_args_list]

    def test_host_wide_prune_follows_a_removed_stack(self) -> None:
        self.assertEqual(
            self._finish("done", STACK),
            [["image", "prune", "-f"], ["builder", "prune", "-f"]],
        )

    def test_nothing_is_pruned_without_a_removed_stack(self) -> None:
        self.assertEqual(self._finish("done", ["local-branch"]), [])
        self.assertEqual(self._finish("skipped: busy", STACK), [])

    def test_a_refused_repository_skips_the_host_wide_prune(self) -> None:
        self.assertEqual(self._finish("done", STACK, "refused: no default"), [])


if __name__ == "__main__":
    unittest.main()
