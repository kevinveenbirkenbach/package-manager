from __future__ import annotations

import unittest
from unittest.mock import MagicMock, patch

from pkgmgr.actions.branch import default_ref, tree
from pkgmgr.actions.branch.sweep import classify
from pkgmgr.core.git.errors import GitRunError

UPSTREAM_MAIN = "refs/remotes/upstream/main"
FAILURES = (
    GitRunError("git timed out"),
    FileNotFoundError(2, "No such file or directory", "/repo"),
)


def run(
    remotes: list[str], shas: list[str | None], ref: str | None, ancestry: object
) -> tuple[list[bool | None], MagicMock, MagicMock]:
    """
    Args:
        remotes: the configured remote names.
        shas: the local tip of each serialized item.
        ref: what remote_default_ref finds for upstream.
        ancestry: side effect of the ancestry check.

    Returns:
        upstream_merged per item, the default-ref mock and the ancestry mock.
    """
    found = [{"local_sha": sha} for sha in shas]
    with (
        patch.object(default_ref, "remote_default_ref", return_value=ref) as look,
        patch.object(classify, "_is_ancestor", side_effect=ancestry) as check,
    ):
        tree._upstream_merged("/repo", remotes, found)
    return [item["upstream_merged"] for item in found], look, check


class TestUpstreamMerged(unittest.TestCase):
    def test_each_tip_is_checked_against_the_upstream_default(self) -> None:
        merged, look, check = run(
            ["origin", "upstream"],
            ["a", "b", None],
            UPSTREAM_MAIN,
            lambda sha, ref, root: sha == "a",
        )
        self.assertEqual(merged, [True, False, None])
        look.assert_called_once_with("/repo", "upstream")
        self.assertEqual(
            [call.args for call in check.call_args_list],
            [("a", UPSTREAM_MAIN, "/repo"), ("b", UPSTREAM_MAIN, "/repo")],
        )

    def test_failed_ancestry_check_gives_null_and_scans_on(self) -> None:
        for error in FAILURES:
            with self.subTest(type(error).__name__):
                merged, _, check = run(
                    ["origin", "upstream"], ["a", "b"], UPSTREAM_MAIN, error
                )
                self.assertEqual(merged, [None, None])
                self.assertEqual(check.call_count, 2)

    def test_without_an_upstream_remote_nothing_is_checked(self) -> None:
        merged, look, check = run(["origin"], ["a"], UPSTREAM_MAIN, None)
        self.assertEqual(merged, [None])
        look.assert_not_called()
        check.assert_not_called()

    def test_a_failed_default_lookup_gives_null_and_scans_on(self) -> None:
        for error in FAILURES:
            with self.subTest(type(error).__name__):
                found = [{"local_sha": "a"}, {"local_sha": None, "head": "b"}]
                with (
                    patch.object(default_ref, "remote_default_ref", side_effect=error),
                    patch.object(classify, "_is_ancestor") as check,
                ):
                    tree._upstream_merged("/repo", ["upstream"], found)
                self.assertEqual(
                    [item["upstream_merged"] for item in found], [None, None]
                )
                check.assert_not_called()

    def test_a_detached_head_is_checked_when_no_local_branch_exists(self) -> None:
        found = [{"local_sha": None, "head": "b"}]
        with (
            patch.object(default_ref, "remote_default_ref", return_value=UPSTREAM_MAIN),
            patch.object(classify, "_is_ancestor", return_value=True) as check,
        ):
            tree._upstream_merged("/repo", ["upstream"], found)
        self.assertEqual(found[0]["upstream_merged"], True)
        check.assert_called_once_with("b", UPSTREAM_MAIN, "/repo")

    def test_an_upstream_without_a_default_gives_null(self) -> None:
        merged, _, check = run(["upstream"], ["a"], None, None)
        self.assertEqual(merged, [None])
        check.assert_not_called()
