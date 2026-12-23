from __future__ import annotations

import unittest
from unittest.mock import patch

from pkgmgr.actions.install.installers.nix.installer import NixFlakeInstaller

from ._fakes import FakeNix, FakeRunResult, element, installer_on, repo_ctx


class TestOutputs(unittest.TestCase):
    def _run(self, failing: str) -> FakeNix:
        repo_dir = "/repos/package-manager"
        nix = FakeNix({}, builds={repo_dir: "/nix/store/new"})
        install = nix._install
        nix._install = lambda installable: (
            FakeRunResult(2, "", "error: no such output")
            if installable.endswith(f"#{failing}")
            else install(installable)
        )
        installer_on(nix).run(repo_ctx(repo_dir))
        return nix

    def test_a_required_output_that_fails_ends_with_the_code_of_nix(self) -> None:
        with self.assertRaises(SystemExit) as raised:
            self._run(failing="pkgmgr")

        self.assertEqual(raised.exception.code, 2)

    def test_an_optional_output_may_fail(self) -> None:
        self.assertEqual(
            list(self._run(failing="default").elements), ["package-manager"]
        )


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

    def test_an_update_removes_the_entry_that_a_moved_checkout_left(self) -> None:
        old = "/nix/store/dkzp7lxwl8zpji2wkgph9695frv64vk7-alpha-1"
        nix = FakeNix(
            {
                "alpha": element("git+file:///old/alpha", old, "default"),
                "alpha-1": element(f"git+file://{ALPHA}", old, "default"),
                "beta": element("git+file:///repos/beta", OLD, "default"),
            },
            builds={ALPHA: NEW},
        )

        self._update(nix, ALPHA)

        self.assertEqual(
            {name: entry["storePaths"] for name, entry in nix.elements.items()},
            {"alpha-1": [NEW], "beta": [OLD]},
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
