from __future__ import annotations

import unittest
from unittest.mock import MagicMock, patch

from pkgmgr.actions.install.installers.nix.installer import NixFlakeInstaller

from ._fakes import FakeNix, FakeRunResult, element, installer_on, repo_ctx


class DummyCtx:
    def __init__(
        self,
        identifier: str = "x",
        repo_dir: str = "/repo",
        quiet: bool = True,
        force_update: bool = False,
    ):
        self.identifier = identifier
        self.repo_dir = repo_dir
        self.quiet = quiet
        self.force_update = force_update


class TestNixFlakeInstallerCore(unittest.TestCase):
    def test_install_only_success_returns(self) -> None:
        ins = NixFlakeInstaller()
        ins.supports = MagicMock(return_value=True)

        ins._retry = MagicMock()
        ins._retry.run_with_retry.return_value = FakeRunResult(0, "", "")
        ins._conflicts = MagicMock()
        ins._profile = MagicMock()
        ins._runner = MagicMock()

        ctx = DummyCtx(identifier="lib", repo_dir="/repo", quiet=True)
        ins.run(ctx)
        ins._retry.run_with_retry.assert_called()

    def test_conflict_resolver_success_short_circuits(self) -> None:
        ins = NixFlakeInstaller()
        ins.supports = MagicMock(return_value=True)

        ins._retry = MagicMock()
        ins._retry.run_with_retry.return_value = FakeRunResult(1, "out", "err")
        ins._conflicts = MagicMock()
        ins._conflicts.resolve.return_value = True
        ins._profile = MagicMock()
        ins._runner = MagicMock()

        ctx = DummyCtx(identifier="lib", repo_dir="/repo", quiet=True)
        ins.run(ctx)
        ins._conflicts.resolve.assert_called()

    def test_mandatory_failure_raises_systemexit(self) -> None:
        ins = NixFlakeInstaller()
        ins.supports = MagicMock(return_value=True)

        ins._retry = MagicMock()
        ins._retry.run_with_retry.return_value = FakeRunResult(2, "", "no")
        ins._conflicts = MagicMock()
        ins._conflicts.resolve.return_value = False
        ins._profile = MagicMock()
        ins._profile.find_installed_indices_for_output.return_value = []
        ins._runner = MagicMock()
        ins._runner.run.return_value = FakeRunResult(2, "", "")

        ctx = DummyCtx(identifier="lib", repo_dir="/repo", quiet=True)
        with self.assertRaises(SystemExit) as cm:
            ins.run(ctx)
        self.assertEqual(cm.exception.code, 2)

    def test_optional_failure_does_not_raise(self) -> None:
        ins = NixFlakeInstaller()
        ins.supports = MagicMock(return_value=True)

        results = [
            FakeRunResult(0, "", ""),
            FakeRunResult(2, "", ""),
        ]

        def run_with_retry(ctx, runner, cmd):
            return results.pop(0)

        ins._retry = MagicMock()
        ins._retry.run_with_retry.side_effect = run_with_retry
        ins._conflicts = MagicMock()
        ins._conflicts.resolve.return_value = False
        ins._profile = MagicMock()
        ins._profile.find_installed_indices_for_output.return_value = []
        ins._runner = MagicMock()
        ins._runner.run.return_value = FakeRunResult(2, "", "")

        ctx = DummyCtx(identifier="pkgmgr", repo_dir="/repo", quiet=True)
        ins.run(ctx)  # must not raise


ALPHA = "/repos/alpha"
OLD = "/nix/store/old-alpha"
NEW = "/nix/store/new-alpha"


class TestUpdate(unittest.TestCase):
    def _profile(self, builds: dict[str, str]) -> FakeNix:
        return FakeNix(
            {"alpha": element(f"git+file://{ALPHA}", OLD, "default")}, builds
        )

    def _update(self, nix: FakeNix, repo_dir: str) -> None:
        installer_on(nix).run(repo_ctx(repo_dir, force_update=True))

    def test_an_update_installs_the_new_build(self) -> None:
        nix = self._profile({ALPHA: NEW})
        nix.elements["beta"] = element(
            "git+file:///repos/beta", "/nix/store/beta", "default"
        )

        self._update(nix, ALPHA)

        self.assertEqual(nix.elements["alpha"]["storePaths"], [NEW])
        self.assertEqual(nix.elements["beta"]["storePaths"], ["/nix/store/beta"])

    def test_a_failed_update_is_reported_and_keeps_the_old_build(self) -> None:
        nix = self._profile({})

        with self.assertRaises(SystemExit):
            self._update(nix, ALPHA)

        self.assertEqual(nix.elements["alpha"]["storePaths"], [OLD])

    def test_two_entries_of_one_flake_are_updated_together(self) -> None:
        repo_dir = "/repos/package-manager"
        nix = FakeNix(
            {
                "pkgmgr": element(f"git+file://{repo_dir}", OLD, "pkgmgr"),
                "package-manager": element(f"git+file://{repo_dir}", OLD, "default"),
            },
            builds={repo_dir: NEW},
        )

        self._update(nix, repo_dir)

        self.assertEqual(
            [entry["storePaths"] for entry in nix.elements.values()], [[NEW], [NEW]]
        )

    def test_an_update_waits_for_a_rate_limit_to_pass(self) -> None:
        nix = self._profile({ALPHA: NEW})
        nix.rate_limited = 1

        with patch("pkgmgr.actions.install.installers.nix.retry.time.sleep"):
            self._update(nix, ALPHA)

        self.assertEqual(nix.elements["alpha"]["storePaths"], [NEW])

    def test_an_update_installs_what_the_profile_lacks(self) -> None:
        nix = FakeNix({}, builds={ALPHA: NEW})

        self._update(nix, ALPHA)

        self.assertEqual(nix.elements["alpha"]["storePaths"], [NEW])

    def test_previewing_an_update_runs_nothing_and_does_not_fail(self) -> None:
        installer = NixFlakeInstaller()
        installer.supports = lambda _ctx: True
        ctx = repo_ctx(ALPHA, force_update=True)
        ctx.preview = True

        with patch("subprocess.run") as run:
            installer.run(ctx)

        run.assert_not_called()
