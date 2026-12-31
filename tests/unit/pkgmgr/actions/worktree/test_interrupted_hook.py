from __future__ import annotations

import os
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from pkgmgr.actions.worktree import hooks
from tests.support.programs import all_gone, heed_ctrl_c, pressed

PROGRAMS = Path(__file__).with_name("programs")
LONG_S = 60


class InterruptedHookTests(unittest.TestCase):
    def setUp(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.folder = scratch.name
        self.pids = Path(self.folder, "pids")
        variables = patch.dict(os.environ, {"PID_FILE": str(self.pids)})
        variables.start()
        self.addCleanup(variables.stop)
        heed_ctrl_c(self)

    def _run(self, program: str, **output: object) -> None:
        command = [str(PROGRAMS / program)]
        hooks.run_hook(hooks.INIT_HOOK, command, self.folder, check=False, **output)

    def test_ctrl_c_stops_the_hook_and_what_it_started(self) -> None:
        captured = {"stdout": subprocess.PIPE, "stderr": subprocess.PIPE}
        for program in ("hangs.sh", "hangs_on.sh"):
            for output in ({}, captured):
                with (
                    self.subTest(program=program, captured=bool(output)),
                    patch.object(hooks, "HOOK_GRACE", 1),
                ):
                    with pressed(self, self.pids, times=1):
                        self._run(program, **output)

                    self.assertTrue(all_gone(self.pids))

    def test_a_second_ctrl_c_waits_for_no_hook_that_goes_on(self) -> None:
        started = time.monotonic()

        with (
            patch.object(hooks, "HOOK_GRACE", LONG_S),
            pressed(self, self.pids, times=2),
        ):
            self._run("hangs_on.sh")

        self.assertLess(time.monotonic() - started, LONG_S / 2)
        self.assertTrue(all_gone(self.pids))

    def test_a_hook_that_is_done_leaves_running_what_it_started(self) -> None:
        self._run("starts_a_server.sh")

        self.addCleanup(os.kill, int(self.pids.read_text()), 9)
        self.assertTrue(Path("/proc", self.pids.read_text().strip()).exists())


if __name__ == "__main__":
    unittest.main()
