from __future__ import annotations

import os
import re
import shutil
import unittest
from unittest.mock import patch

from pkgmgr.cli.context import CLIContext
from pkgmgr.core.command.ink import create_ink
from tests.support.cli import run_cli
from tests.support.git_sandbox import isolated_root

needs_make = unittest.skipUnless(shutil.which("make"), "make is not available")


class DeinstallCase(unittest.TestCase):
    def setUp(self) -> None:
        self.root = isolated_root(self, {})
        self.bin = os.path.join(self.root, "bin")
        self.repos: list[dict] = []
        self.ctx = CLIContext(
            config_merged={},
            repositories_base_dir=os.path.join(self.root, "base"),
            all_repositories=self.repos,
            binaries_dir=self.bin,
            user_config_path=os.path.join(self.root, "config.yaml"),
        )

    def _directory(self, repo: dict) -> str:
        parts = repo["provider"], repo["account"], repo["repository"]
        return os.path.expanduser(
            repo.get("directory")
            or os.path.join(self.ctx.repositories_base_dir, *parts)
        )

    def _link(self, repo: dict) -> None:
        create_ink(
            repo, self.ctx.repositories_base_dir, self.bin, self.repos, quiet=True
        )

    def _installed(self, name: str, makefile: str = "", **settings: str) -> dict:
        repo = {
            "provider": "github.com",
            "account": "me",
            "repository": name,
            **settings,
        }
        directory = self._directory(repo)
        os.makedirs(directory)
        files = {
            "main.sh": "#!/bin/sh\n",
            **({"Makefile": makefile} if makefile else {}),
        }
        for file, text in files.items():
            with open(os.path.join(directory, file), "w") as fh:
                fh.write(text)
        repo["command"] = os.path.join(directory, "main.sh")
        self.repos.append(repo)
        self._link(repo)
        return repo

    def _deinstall(self, typed: str, *names: str) -> tuple[int, str, str]:
        return run_cli(["deinstall", *names], self.ctx, typed)

    def _links(self) -> list[str]:
        return sorted(os.listdir(self.bin))


class TestDeinstallLinks(DeinstallCase):
    def test_one_yes_removes_the_identifier_and_the_alias_link(self) -> None:
        self._installed("demo", alias="d")
        self.assertEqual(self._links(), ["d", "demo"])
        self.assertEqual(self._deinstall("y\n", "demo")[0], 0)
        self.assertEqual(self._links(), [])

    def test_a_name_two_repositories_share_is_deinstalled_by_its_alias(self) -> None:
        self.repos.append(
            {"provider": "github.com", "account": "you", "repository": "demo"}
        )
        self._installed("demo", alias="d")
        self.assertEqual(self._links(), ["d"])
        self.assertEqual(self._deinstall("y\n", "github.com/me/demo")[0], 0)
        self.assertEqual(self._links(), [])

    def test_links_to_a_deleted_command_go_as_well(self) -> None:
        demo = self._installed("demo", alias="d")
        shutil.rmtree(self._directory(demo))
        self.assertEqual(self._deinstall("y\n", "demo")[0], 0)
        self.assertEqual(self._links(), [])

    def test_an_alias_link_no_repository_claims_goes(self) -> None:
        self._installed("demo", alias="d")
        alias = os.path.join(self.bin, "d")
        os.remove(alias)
        os.symlink("/nowhere/venv/bin/demo", alias)
        self._deinstall("y\n", "demo")
        self.assertEqual(self._links(), [])

    def test_an_alias_link_to_another_repositorys_link_stays(self) -> None:
        self._installed("other")
        self._installed("demo", alias="d")
        alias = os.path.join(self.bin, "d")
        os.remove(alias)
        os.symlink(os.path.join(self.bin, "other"), alias)
        self._deinstall("y\n", "demo")
        self.assertEqual(self._links(), ["d", "other"])

    def test_an_alias_link_into_another_repositorys_directory_stays(self) -> None:
        other = self._installed("other", directory="~/work/other")
        self._installed("demo", alias="d")
        alias = os.path.join(self.bin, "d")
        os.remove(alias)
        os.symlink(other["command"], alias)
        self._deinstall("y\n", "demo")
        self.assertEqual(self._links(), ["d", "other"])

    def _relinked(self, program: str) -> None:
        """The link of `demo` leads to a program outside every repository."""
        self._installed("demo")
        link = os.path.join(self.bin, "demo")
        os.remove(link)
        os.makedirs(os.path.dirname(program))
        with open(program, "w") as fh:
            fh.write("#!/bin/sh\n")
        os.symlink(program, link)

    def test_a_link_another_tool_made_stays_and_is_named(self) -> None:
        program = os.path.join(self.root, "pipx", "venvs", "demo", "bin", "demo")
        self._relinked(program)
        code, out, _ = self._deinstall("y\n", "demo")
        self.assertEqual((code, self._links()), (0, ["demo"]))
        self.assertNotIn("[y/N]", out)
        for path in (os.path.join(self.bin, "demo"), program):
            self.assertIn(path, out)

    def test_a_link_to_an_installed_program_of_that_name_goes(self) -> None:
        tools = os.path.join(self.root, "tools")
        venv = os.path.join(self.root, "home", ".venvs", "demo", "bin")
        path = os.pathsep.join([tools, os.environ["PATH"]])
        with patch.dict(os.environ, {"PATH": path}):
            for folder in (tools, venv):
                with self.subTest(folder=folder):
                    self._relinked(os.path.join(folder, "demo"))
                    self.assertEqual(self._deinstall("y\n", "demo")[0], 0)
                    self.assertEqual(self._links(), [])
                    shutil.rmtree(self._directory(self.repos.pop()))

    def test_the_repository_linked_last_keeps_a_name_both_want(self) -> None:
        demo = self._installed("demo", alias="other")
        other = self._installed("other")
        self._deinstall("y\n", "demo")
        self.assertEqual(self._links(), ["other"])
        self._link(other)
        self._link(demo)
        self._deinstall("y\n", "github.com/me/other")
        self.assertEqual(self._links(), ["demo", "other"])

    def test_preview_changes_nothing(self) -> None:
        self._installed("demo", alias="d", makefile="deinstall:\n\ttouch ran\n")
        code, out, _ = self._deinstall("y\n", "demo", "--preview")
        self.assertEqual((code, self._links()), (0, ["d", "demo"]))
        self.assertFalse(
            os.path.exists(os.path.join(self._directory(self.repos[0]), "ran"))
        )
        self.assertIn("make deinstall", out)

    def test_a_stuck_link_fails_after_every_repository(self) -> None:
        self._installed("bad")
        self._installed("good")
        stuck = os.path.join(self.bin, "bad")
        remove = os.remove

        def fail_on_stuck(path: str) -> None:
            if path == stuck:
                raise PermissionError(13, "Permission denied", path)
            remove(path)

        with patch("os.remove", fail_on_stuck):
            code, _, err = self._deinstall("y\ny\n", "bad", "good")
        self.assertEqual((code, self._links()), (1, ["bad"]))
        self.assertIn(stuck, err)


@needs_make
class TestMakeDeinstall(DeinstallCase):
    def _ran(self, repo: dict) -> bool:
        return os.path.exists(os.path.join(self._directory(repo), "ran"))

    def test_no_skips_the_links_and_make(self) -> None:
        demo = self._installed("demo", alias="d", makefile="deinstall:\n\ttouch ran\n")
        for typed in ("n\n", ""):
            with self.subTest(typed=typed):
                self.assertEqual(self._deinstall(typed, "demo")[0], 1)
                self.assertEqual(self._links(), ["d", "demo"])
                self.assertFalse(self._ran(demo))

    def test_the_next_repository_is_asked_about_after_a_no(self) -> None:
        self._installed("demo")
        self._installed("next")
        self.assertEqual(self._deinstall("n\ny\n", "demo", "next")[0], 1)
        self.assertEqual(self._links(), ["demo"])

    def test_the_question_names_both_links_and_make(self) -> None:
        demo = self._installed("demo", alias="d", makefile="deinstall:\n\ttouch ran\n")
        question = self._deinstall("n\n", "demo")[1].partition("[y/N]")[0]
        links = [os.path.join(self.bin, name) for name in ("demo", "d")]
        for part in (*links, "make deinstall", self._directory(demo)):
            self.assertRegex(question, re.escape(part) + r"\b")

    def test_yes_runs_it_in_the_configured_directory(self) -> None:
        demo = self._installed(
            "demo", directory="~/work/demo", makefile="deinstall:\n\ttouch ran\n"
        )
        self.assertEqual(self._deinstall("y\n", "demo")[0], 0)
        self.assertTrue(self._ran(demo))

    def test_make_does_not_start_without_that_target(self) -> None:
        demo = self._installed(
            "demo", makefile="X := $(shell touch ran)\ninstall:\n\ttrue\n"
        )
        self.assertEqual(self._deinstall("y\n", "demo")[0], 0)
        self.assertFalse(self._ran(demo))

    def test_a_rule_that_a_makefile_only_leads_to_is_offered_with_a_warning(
        self,
    ) -> None:
        for name, linked in (("included", False), ("linked", True)):
            with self.subTest(name=name):
                demo = self._installed(name)
                rules = os.path.join(self._directory(demo), "rules.mk")
                makefile = os.path.join(self._directory(demo), "Makefile")
                with open(rules, "w") as fh:
                    fh.write("install deinstall:\n\ttouch ran\n")
                if linked:
                    os.symlink("rules.mk", makefile)
                else:
                    with open(makefile, "w") as fh:
                        fh.write("include rules.mk\n")

                code, out, _ = self._deinstall("y\n", name)

                self.assertIn("may be missing", out.partition("[y/N]")[0])
                self.assertEqual((code, self._ran(demo)), (0, True))

    def test_its_failure_fails_after_every_repository(self) -> None:
        self._installed("bad", makefile="deinstall:\n\tfalse\n")
        good = self._installed("good", makefile="deinstall:\n\ttouch ran\n")
        code, _, err = self._deinstall("y\ny\n", "bad", "good")
        self.assertEqual((code, self._ran(good)), (1, True))
        self.assertIn("make deinstall", err)

    def test_help_names_it(self) -> None:
        listed = run_cli(["--help"], self.ctx)[1].splitlines()
        line = next(line for line in listed if line.split()[:1] == ["deinstall"])
        self.assertIn("make deinstall", line)
        detail = run_cli(["deinstall", "--help"], self.ctx)[1]
        self.assertIn("make deinstall", " ".join(detail.split()))


if __name__ == "__main__":
    unittest.main()
