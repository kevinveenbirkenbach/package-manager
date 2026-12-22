from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import unittest
from functools import partial
from importlib import import_module
from pathlib import Path

import pkgmgr
from pkgmgr import cli
from pkgmgr.cli import dispatch
from pkgmgr.cli.commands import repos
from pkgmgr.cli.parser import _REGISTRARS, create_parser

_REPORT = """
import sys
from pkgmgr.cli import main
sys.argv = ["pkgmgr", *sys.argv[1:]]
try:
    main()
finally:
    print("MODULES", *sys.modules, file=sys.stderr)
"""


def _subparsers(parser: argparse.ArgumentParser) -> argparse._SubParsersAction:
    return next(
        action
        for action in parser._actions
        if isinstance(action, argparse._SubParsersAction)
    )


class TestImportedModules(unittest.TestCase):
    def _run(self, *argv: str) -> subprocess.CompletedProcess:
        source = str(Path(pkgmgr.__file__).resolve().parents[1])
        path = os.pathsep.join([source, *filter(None, sys.path)])
        with tempfile.TemporaryDirectory() as home:
            return subprocess.run(
                [sys.executable, "-c", _REPORT, *argv],
                cwd=home,
                env={**os.environ, "HOME": home, "PYTHONPATH": path},
                capture_output=True,
                text=True,
                check=False,
            )

    def _actions(self, *argv: str) -> set[str]:
        result = self._run(*argv)
        self.assertEqual(result.returncode, 0, result.stderr)
        modules = result.stderr.rpartition("MODULES")[2].split()
        self.assertIn("pkgmgr.cli.parser", modules)
        return {name for name in modules if name.startswith("pkgmgr.actions.")}

    def test_a_command_imports_only_its_own_actions(self) -> None:
        self.assertEqual(self._actions("--version"), set())
        self.assertEqual(self._actions("path", "--all"), set())
        self.assertEqual(
            self._actions("list"),
            {"pkgmgr.actions.repository", "pkgmgr.actions.repository.list"},
        )

    def test_an_unknown_flag_still_shows_every_command_in_the_usage(self) -> None:
        result = self._run("list", "--no-such-flag")

        self.assertEqual(result.returncode, 2)
        self.assertIn("unrecognized arguments: --no-such-flag", result.stderr)
        for command in ("archive", "pull", "worktree"):
            self.assertIn(command, result.stderr.partition("error:")[0])

    def test_every_function_named_as_a_string_exists(self) -> None:
        candidates = [
            *vars(cli).values(),
            *vars(dispatch).values(),
            *dispatch._HANDLERS_WITH_SELECTION.values(),
            *dispatch._HANDLERS_WITHOUT_SELECTION.values(),
            *vars(repos).values(),
        ]
        names = {item.args for item in candidates if isinstance(item, partial)}
        self.assertIn(("pkgmgr.cli.proxy", "maybe_handle_proxy"), names)
        self.assertIn(("pkgmgr.actions.install", "install_repos"), names)
        for module, name in names:
            with self.subTest(module=module):
                self.assertTrue(callable(getattr(import_module(module), name)))


class TestParserOfOneCommand(unittest.TestCase):
    def test_each_registrar_adds_exactly_the_commands_it_is_listed_with(self) -> None:
        for names, register in _REGISTRARS:
            with self.subTest(names=names):
                subparsers = argparse.ArgumentParser().add_subparsers()
                register(subparsers)
                self.assertEqual(set(subparsers.choices), set(names))

    def test_a_command_gets_the_same_help_with_and_without_the_others(self) -> None:
        for name, full in _subparsers(create_parser("d")).choices.items():
            with self.subTest(command=name):
                alone = _subparsers(create_parser("d", [name, "--help"])).choices
                self.assertEqual(alone[name].format_help(), full.format_help())

    def test_only_a_bare_version_call_leaves_the_commands_out(self) -> None:
        for argv in (["--version"], ["--json", "--version"]):
            self.assertEqual(_subparsers(create_parser("d", argv)).choices, {})
        for argv in (
            *([], ["--json"], ["--version", "list"], ["--version", "-h"]),
            ["pull", "--=x"],
        ):
            with self.subTest(argv=argv):
                self.assertIn("list", _subparsers(create_parser("d", argv)).choices)


if __name__ == "__main__":
    unittest.main()
