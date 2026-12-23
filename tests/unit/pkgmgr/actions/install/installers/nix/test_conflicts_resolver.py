from __future__ import annotations

import unittest
from pathlib import Path
from types import SimpleNamespace

from pkgmgr.actions.install.installers.nix.conflicts import NixConflictResolver
from pkgmgr.actions.install.installers.nix.runner import CommandRunner
from tests.support.git_sandbox import isolated_root
from tests.support.programs import fake_programs

from ._fakes import FakeRetry, FakeRunner, FakeRunResult


class FakeProfile:
    def __init__(self, *tokens: str) -> None:
        self._tokens = list(tokens)

    def find_remove_tokens_for_store_prefixes(self, ctx, runner, prefixes):
        return []

    def find_remove_tokens_for_output(self, ctx, runner, output):
        return self._tokens


class TestNixConflictResolver(unittest.TestCase):
    def _resolve(self, runner, profile: FakeProfile, stderr: str) -> bool:
        resolver = NixConflictResolver(
            runner=runner, retry=FakeRetry([FakeRunResult(0)]), profile=profile
        )
        return resolver.resolve(
            SimpleNamespace(quiet=True),
            ["nix", "profile", "install", "/repo#default"],
            stdout="",
            stderr=stderr,
            output="pkgmgr",
            max_rounds=2,
        )

    def test_resolve_removes_tokens_and_retries_success(self) -> None:
        stderr = """
        error: An existing package already provides the following file:
          /nix/store/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa-pkgmgr/bin/pkgmgr
        """
        runner = FakeRunner()

        self.assertTrue(self._resolve(runner, FakeProfile("pkgmgr"), stderr))
        self.assertIn("nix profile remove -- pkgmgr", [c[1] for c in runner.calls])

    def test_resolve_uses_textual_remove_tokens_last_resort(self) -> None:
        stderr = "hint: try:\n  nix profile remove 'pkgmgr-1'\n"
        runner = FakeRunner()

        self.assertTrue(self._resolve(runner, FakeProfile(), stderr))
        self.assertIn("nix profile remove -- pkgmgr-1", [c[1] for c in runner.calls])

    def test_a_name_is_never_taken_for_a_command_or_an_option(self) -> None:
        root = Path(isolated_root(self, {}))
        calls = fake_programs(self, {"nix": ""})
        stderr = "nix profile remove 'a;:>injected'\nnix profile remove --all\n"

        self.assertTrue(self._resolve(CommandRunner(), FakeProfile(), stderr))
        self.assertEqual(
            calls(),
            [
                ["nix", "profile", "remove", "--", name]
                for name in ("a;:>injected", "--all")
            ],
        )
        self.assertFalse((root / "injected").exists())
