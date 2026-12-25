from __future__ import annotations

import contextlib
import io
import unittest
from unittest.mock import patch

from pkgmgr.actions.install.context import RepoContext
from pkgmgr.actions.install.installers.base import BaseInstaller
from pkgmgr.actions.install.pipeline import InstallationPipeline

NIX_COMMAND = "/nix/store/abc-demo/bin/demo"


class Hook(BaseInstaller):
    def __init__(self, layer: str | None, fails: bool = False) -> None:
        self.layer = layer
        self.fails = fails
        self.ran = False

    def supports(self, _ctx: RepoContext) -> bool:
        return True

    def run(self, _ctx: RepoContext) -> None:
        self.ran = True
        if self.fails:
            raise SystemExit(2)


def _run(hooks: list[Hook], force_update: bool = False, quiet: bool = False) -> str:
    """
    Args:
        hooks: the hooks to try for a repository whose command comes from Nix.
        force_update: whether an upgrade is requested.
        quiet: whether the pipeline keeps its own words to itself.

    Returns:
        What the pipeline printed.
    """
    repo = {"repository": "demo"}
    ctx = RepoContext(
        repo=repo,
        identifier="demo",
        repo_dir="/repos/demo",
        repositories_base_dir="/repos",
        bin_dir="/repos/bin",
        all_repos=[repo],
        no_verification=False,
        preview=False,
        quiet=quiet,
        clone_mode="ssh",
        update_dependencies=False,
        force_update=force_update,
    )
    out = io.StringIO()
    with (
        patch(
            "pkgmgr.actions.install.pipeline.resolve_command_for_repo",
            return_value=NIX_COMMAND,
        ),
        patch("pkgmgr.actions.install.pipeline.create_ink"),
        contextlib.redirect_stdout(out),
    ):
        InstallationPipeline(hooks).run(ctx)
    return out.getvalue()


class TestPipelineMessages(unittest.TestCase):
    def test_a_hook_below_the_present_command_is_skipped(self) -> None:
        hook = Hook("python")
        self.assertIn("demo", _run([hook]))
        self.assertFalse(hook.ran)

    def test_a_hook_of_the_same_layer_runs_only_for_an_upgrade(self) -> None:
        for upgrade in (False, True):
            with self.subTest(upgrade=upgrade):
                hook = Hook("nix")
                _run([hook], force_update=upgrade)
                self.assertIs(hook.ran, upgrade)

    def test_a_failed_hook_hands_over_to_one_of_an_unknown_layer(self) -> None:
        failed, homemade, last = Hook("os-packages", True), Hook("homemade"), Hook(None)
        _run([failed, homemade, last])
        self.assertEqual((failed.ran, homemade.ran, last.ran), (True, True, False))

    def test_a_failed_hook_never_offers_to_skip_the_verification(self) -> None:
        self.assertNotIn(
            "--no-verification", _run([Hook("os-packages", True), Hook("homemade")])
        )

    def test_quiet_leaves_the_words_out(self) -> None:
        self.assertEqual(_run([Hook("python")], quiet=True), "")
        self.assertEqual(_run([Hook("nix")], force_update=True, quiet=True), "")


if __name__ == "__main__":
    unittest.main()
