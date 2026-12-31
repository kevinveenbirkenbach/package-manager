from __future__ import annotations

import io
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from pkgmgr.actions.install.installers.nix import NixFlakeInstaller
from pkgmgr.actions.install.installers.nix.types import RunResult

from ..nix._fakes import repo_ctx
from ._errors import BROKEN_DOWNLOADS, LASTING_ERRORS

BREAKS_OFF = "no answer in time"
RATE_LIMIT = "error: HTTP error 403: API rate limit exceeded"


class NixStandIn:
    """
    Attributes:
        errors: what each next installation prints before it fails; the ones after
            that succeed.
        installs: how many installations were started.
    """

    def __init__(self, *errors: str) -> None:
        self.errors = [*errors]
        self.installs = 0

    def run(self, _ctx, cmd: list[str], **_options: bool) -> RunResult:
        if cmd[2] != "install":
            return RunResult(0, "{}", "")
        self.installs += 1
        failed = bool(self.errors)
        return RunResult(int(failed), "", self.errors.pop(0) if failed else "")


class BrokenDownloadTests(unittest.TestCase):
    def _install(self, nix: NixStandIn) -> tuple[list[int], int | None]:
        """
        Returns:
            The pauses in seconds, and the exit code when the installation failed.
        """
        installer = NixFlakeInstaller()
        installer.supports = lambda _ctx: True
        installer._runner = nix
        installer._conflicts._runner = nix
        module = "pkgmgr.actions.install.installers.nix.retry"
        with (
            patch(f"{module}.time.sleep") as sleep,
            patch(f"{module}.random.randint", return_value=0),
            redirect_stdout(io.StringIO()),
        ):
            code = None
            try:
                installer.run(repo_ctx("/repos/tool"))
            except SystemExit as exc:
                code = exc.code
        return [call.args[0] for call in sleep.call_args_list], code

    def test_a_download_that_broke_off_does_not_end_the_installation(self) -> None:
        for reason, text in BROKEN_DOWNLOADS.items():
            with self.subTest(reason=reason):
                nix = NixStandIn(text)

                self.assertEqual(self._install(nix), ([5], None))
                self.assertEqual(nix.installs, 2)

    def test_an_error_that_stays_ends_it_at_once(self) -> None:
        for reason, text in LASTING_ERRORS.items():
            with self.subTest(reason=reason):
                nix = NixStandIn(text)

                self.assertEqual(self._install(nix), ([], 1))
                self.assertEqual(nix.installs, 1)

    def test_a_cache_that_stays_away_is_asked_only_a_few_times(self) -> None:
        nix = NixStandIn(*[BROKEN_DOWNLOADS[BREAKS_OFF]] * 9)

        self.assertEqual(self._install(nix), ([5, 15, 30], 1))
        self.assertEqual(nix.installs, 4)

    def test_a_rate_limit_between_two_broken_downloads_keeps_its_own_pause(
        self,
    ) -> None:
        text = BROKEN_DOWNLOADS[BREAKS_OFF]
        nix = NixStandIn(text, RATE_LIMIT, text)

        self.assertEqual(self._install(nix), ([5, 30, 15], None))


if __name__ == "__main__":
    unittest.main()
