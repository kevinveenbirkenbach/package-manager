from __future__ import annotations

import io
import unittest
from contextlib import redirect_stderr
from types import SimpleNamespace
from unittest.mock import patch

from pkgmgr.actions.branch import gc
from pkgmgr.actions.branch.sweep import probes


class TestFinishPrune(unittest.TestCase):
    def _finish(self, refused: str | None) -> list[list[str]]:
        done = SimpleNamespace(
            repo="/srv/done",
            refused=None,
            scope="all",
            containers=[],
            items=[SimpleNamespace(result="done")],
        )
        other = SimpleNamespace(
            repo="/srv/other", refused=refused, scope="all", containers=[], items=[]
        )
        with (
            patch.object(probes, "_docker", return_value="") as docker,
            redirect_stderr(io.StringIO()),
        ):
            gc._finish([done, other])
        return [call.args[0] for call in docker.call_args_list]

    def test_host_wide_prune_follows_a_full_run(self) -> None:
        self.assertEqual(
            self._finish(None), [["image", "prune", "-f"], ["builder", "prune", "-f"]]
        )

    def test_a_refused_repository_skips_the_host_wide_prune(self) -> None:
        self.assertEqual(self._finish("refused: no default"), [])


if __name__ == "__main__":
    unittest.main()
