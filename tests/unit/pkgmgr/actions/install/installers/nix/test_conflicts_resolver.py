from __future__ import annotations

import io
import unittest
from contextlib import redirect_stdout
from itertools import product
from pathlib import Path

from pkgmgr.actions.install.installers.nix.conflicts import NixConflictResolver
from pkgmgr.actions.install.installers.nix.runner import CommandRunner
from tests.support.git_sandbox import isolated_root
from tests.support.programs import fake_programs

from ._fakes import FakeNix, FakeRetry, FakeRunResult, element, installer_on, repo_ctx

OLD = "/nix/store/dkzp7lxwl8zpji2wkgph9695frv64vk7-one-1"
NEW = "/nix/store/l77awz0nrlddj4w90acy9b91il9xqn85-one-2"
OTHER = "/nix/store/95f53kz341q0mkajxgli41ml055km1l1-other-1"
REPO = "/repos/moved/one"
OLDER_ORIGINS = (
    "git+file:///repos/old/one",
    "github:owner/one/main",
    "git+https://a.test/owner/one.git",
)


class TestConflicts(unittest.TestCase):
    def _run(self, nix: FakeNix, update: bool = False) -> str:
        out = io.StringIO()
        with redirect_stdout(out):
            installer_on(nix).run(repo_ctx(REPO, force_update=update))
        return out.getvalue()

    def _refused(self, nix: FakeNix, update: bool = False) -> str:
        out = io.StringIO()
        with redirect_stdout(out), self.assertRaises(SystemExit):
            installer_on(nix).run(repo_ctx(REPO, force_update=update))
        return out.getvalue()

    def test_an_older_origin_of_the_repository_makes_room(self) -> None:
        for origin in OLDER_ORIGINS:
            with self.subTest(origin=origin):
                nix = FakeNix(
                    {
                        "one": element(origin, OLD, "default"),
                        "other": element("github:owner/other", OTHER, "default"),
                    },
                    builds={REPO: NEW},
                )
                nix.programs[origin] = "one"

                self._run(nix)

                self.assertEqual(nix.elements["one"]["storePaths"], [NEW])
                self.assertEqual(nix.elements["other"]["storePaths"], [OTHER])

    def test_a_package_of_another_repository_stays_and_is_named(self) -> None:
        elsewhere = Path(isolated_root(self, {}), "alice", "one")
        elsewhere.mkdir(parents=True)
        origins = ("github:owner/other", "github:alice/one", f"git+file://{elsewhere}")
        others = [element(origin, OTHER, "default") for origin in origins]
        others.append({**others[0], "originalUrl": "", "url": "", "attrPath": ""})
        for other, update in product(others, (False, True)):
            with self.subTest(origin=other["originalUrl"], update=update):
                own = {"one": element(f"git+file://{REPO}", OLD, "default")}
                before = {"other": other, **(own if update else {})}
                nix = FakeNix(before, builds={REPO: NEW})
                nix.programs[other["originalUrl"]] = "one"

                out = self._refused(nix, update)

                self.assertEqual(nix.elements, before)
                self.assertIn("nix profile remove other", out)

    def test_a_second_conflict_brings_the_older_entry_back(self) -> None:
        old = OLDER_ORIGINS[0]
        before = {
            "one": element(old, OLD, "default"),
            "other": element("github:owner/other", OTHER, "default"),
        }
        nix = FakeNix(before, builds={REPO: NEW})
        nix.programs = {"github:owner/other": "one"}

        self._refused(nix)

        self.assertEqual(nix.elements, before)

    def test_a_failure_without_a_conflict_removes_nothing(self) -> None:
        for update in (False, True):
            with self.subTest(update=update):
                before = {"one": element(OLDER_ORIGINS[1], OLD, "default")}
                nix = FakeNix(before, builds={})

                self._refused(nix, update)

                self.assertEqual(nix.elements, before)

    def test_a_key_is_never_taken_for_a_command_or_an_option(self) -> None:
        root = Path(isolated_root(self, {}))
        calls = fake_programs(self, {"nix": ""})
        resolver = NixConflictResolver(
            runner=CommandRunner(), retry=FakeRetry([FakeRunResult(0)]), profile=None
        )

        resolver.replace(repo_ctx(str(root)), ["a;:>injected", "--all"], ["nix"])

        self.assertEqual(
            calls(), [["nix", "profile", "remove", "--", "a;:>injected", "--all"]]
        )
        self.assertFalse((root / "injected").exists())


class TestNumberedProfile(unittest.TestCase):
    def _nix(self, builds: dict[str, str]) -> FakeNix:
        elements = {
            "0": element("github:owner/other", OTHER, "default"),
            "1": element(f"git+file://{REPO}", OLD, "default"),
        }
        return FakeNix(elements, builds, numbered=True)

    def _paths(self, nix: FakeNix) -> list[list[str]]:
        return [entry["storePaths"] for entry in nix.elements.values()]

    def test_the_own_entry_gets_the_new_build(self) -> None:
        for update in (False, True):
            with self.subTest(update=update):
                nix = self._nix({REPO: NEW})

                installer_on(nix).run(repo_ctx(REPO, force_update=update))

                self.assertEqual(self._paths(nix), [[OTHER], [NEW]])

    def test_an_entry_of_an_older_origin_makes_room(self) -> None:
        for update in (False, True):
            with self.subTest(update=update):
                nix = self._nix({REPO: NEW})
                nix.elements["0"] = element(OLDER_ORIGINS[0], OTHER, "default")

                installer_on(nix).run(repo_ctx(REPO, force_update=update))

                self.assertEqual(self._paths(nix), [[NEW]])

    def test_a_failed_build_keeps_every_entry(self) -> None:
        for update in (False, True):
            with self.subTest(update=update):
                nix = self._nix({})

                with self.assertRaises(SystemExit):
                    installer_on(nix).run(repo_ctx(REPO, force_update=update))

                self.assertEqual(self._paths(nix), [[OTHER], [OLD]])
