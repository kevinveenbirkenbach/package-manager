from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path

import yaml

from tests.support.programs import fake_programs, needs_programs

ROOT = Path(__file__).resolve().parents[3]
COMMIT_OF_A_TEST = Path(__file__).with_name("fake_programs") / "commit_as_a_test"
REFUSING = """[commit]
gpgsign = true
[gpg]
program = false
[core]
hooksPath = {hooks}
"""
LOCKED = re.compile(r"^([\w.-]+)==([^\s;]+)", re.MULTILINE)


def forge(folder: str, name: str, version: str) -> None:
    """
    Args:
        folder: where the package goes.
        name: a package that the tests install.
        version: the version of it that they want.
    """
    info = f"{name}-{version}.dist-info"
    parts = {
        "METADATA": f"Metadata-Version: 2.1\nName: {name}\nVersion: {version}\n",
        "WHEEL": "Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
        "RECORD": "",
    }
    with zipfile.ZipFile(f"{folder}/{name}-{version}-py3-none-any.whl", "w") as wheel:
        for part, text in parts.items():
            wheel.writestr(f"{info}/{part}", text)


class HostSuiteTests(unittest.TestCase):
    def test_a_suite_gets_all_that_its_tests_import_and_no_token(self) -> None:
        tools = os.environ["PATH"]
        names = ("GH_TOKEN", "GITHUB_TOKEN", "NIX_CONFIG", "PKGMGR_PYPI_TOKEN")
        tokens = dict.fromkeys(names, "secret")
        calls = fake_programs(self, {"python3": "! env | grep -q secret"})
        subprocess.run(
            ["/bin/bash", "scripts/test/test-host.sh", "tests/integration"],
            cwd=ROOT,
            env={
                **os.environ,
                **tokens,
                "PATH": f"{os.environ['PATH']}{os.pathsep}{tools}",
            },
            check=True,
            capture_output=True,
        )
        made = [call[2:] for call in calls() if call[1] == "-m"]
        self.assertEqual([call[0] for call in made], ["venv", "pip", "tests.run"])
        self.assertRegex(" ".join(made[1]), r" setuptools>=")
        self.assertEqual(made[2][1:4], ["discover", "-s", "tests/integration"])

    def test_a_package_with_other_content_than_the_locked_one_stops_the_run(
        self,
    ) -> None:
        locked = (ROOT / "scripts/test/host/requirements.txt").read_text("utf-8")
        with tempfile.TemporaryDirectory() as index:
            for name, version in LOCKED.findall(locked):
                forge(index, name, version)
            done = subprocess.run(
                ["/bin/bash", "scripts/test/test-host.sh", "tests/docker"],
                cwd=ROOT,
                env={**os.environ, "PIP_NO_INDEX": "1", "PIP_FIND_LINKS": index},
                check=False,
                capture_output=True,
                text=True,
            )

        self.assertNotEqual(done.returncode, 0)
        self.assertIn("DO NOT MATCH THE HASHES", done.stderr)
        self.assertNotIn("Skipped tests:", done.stdout + done.stderr)

    def _developer(self) -> Path:
        """
        Returns:
            A home whose global git settings let no commit through.
        """
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        home = Path(scratch.name)
        hook = home / "hooks" / "pre-commit"
        hook.parent.mkdir()
        hook.symlink_to(shutil.which("false"))
        template = home / "template" / "hooks"
        template.mkdir(parents=True)
        (template / "pre-commit").symlink_to(shutil.which("false"))
        for name in (".gitconfig", "xdg/git/config", "global"):
            settings = home / name
            settings.parent.mkdir(parents=True, exist_ok=True)
            settings.write_text(REFUSING.format(hooks=hook.parent), encoding="utf-8")
        return home

    def test_the_git_settings_of_the_developer_change_nothing(self) -> None:
        home = self._developer()
        seen = home / "docker-config"
        programs = os.environ["PATH"]
        fake_programs(self, {"python3": f'. "{COMMIT_OF_A_TEST}"'})
        inherited = {
            name: value for name, value in os.environ.items() if name != "DOCKER_CONFIG"
        }
        inherited["PATH"] = f"{os.environ['PATH']}{os.pathsep}{programs}"
        own = str(home / "own-docker")
        for settings, docker_config in (
            ({}, f"{home}/.docker"),
            ({"XDG_CONFIG_HOME": str(home / "xdg")}, f"{home}/.docker"),
            ({"GIT_CONFIG_GLOBAL": str(home / "global")}, f"{home}/.docker"),
            ({"DOCKER_CONFIG": own}, own),
            ({"GIT_CONFIG_SYSTEM": str(home / "global")}, f"{home}/.docker"),
            ({"GIT_TEMPLATE_DIR": str(home / "template")}, f"{home}/.docker"),
            (
                {"GIT_CONFIG_PARAMETERS": f"'core.hooksPath={home}/hooks'"},
                f"{home}/.docker",
            ),
            (
                {
                    "GIT_CONFIG_COUNT": "1",
                    "GIT_CONFIG_KEY_0": "core.hooksPath",
                    "GIT_CONFIG_VALUE_0": f"{home}/hooks",
                },
                f"{home}/.docker",
            ),
        ):
            with self.subTest(settings=settings):
                done = subprocess.run(
                    ["/bin/bash", "scripts/test/test-host.sh", "tests/integration"],
                    cwd=ROOT,
                    env={**inherited, **settings, "HOME": str(home), "SEEN": str(seen)},
                    check=False,
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertEqual(seen.read_text(encoding="utf-8"), docker_config)

    @needs_programs("make")
    def test_make_test_runs_the_tests_that_start_containers(self) -> None:
        programs = os.environ["PATH"]
        calls = fake_programs(self, {"bash": ""})
        path = f"{os.environ['PATH']}{os.pathsep}{programs}"
        subprocess.run(
            ["make", "test"],
            cwd=ROOT,
            env={**os.environ, "PATH": path},
            check=True,
            capture_output=True,
        )
        self.assertIn(["bash", "scripts/test/test-host.sh", "tests/docker"], calls())

    def test_shellcheck_reads_the_shell_files_of_every_folder(self) -> None:
        shell = ("top.sh", "tools/inner.sh", "packaging/postinst", "bin/w\u00e4hler")
        with tempfile.TemporaryDirectory() as scratch:
            checkout = Path(scratch)
            script = checkout / "scripts" / "lint" / "shell.sh"
            script.parent.mkdir(parents=True)
            script.write_bytes((ROOT / "scripts" / "lint" / "shell.sh").read_bytes())
            for name, text in (
                ("top.sh", "echo\n"),
                ("tools/inner.sh", "#!/usr/bin/env bash\n"),
                ("packaging/postinst", "#!/bin/sh\n"),
                ("bin/w\u00e4hler", "#!/usr/bin/env bash\n"),
                ("tool.py", "#!/usr/bin/env python3\n"),
                ("README.md", "Start it with:\n#!/bin/sh\n"),
            ):
                (checkout / name).parent.mkdir(exist_ok=True)
                (checkout / name).write_text(text, encoding="utf-8")
            for command in (["init", "--quiet"], ["add", "--all"]):
                subprocess.run(["git", *command], cwd=checkout, check=True)
            programs = os.environ["PATH"]
            calls = fake_programs(self, {"shellcheck": ""})
            path = f"{os.environ['PATH']}{os.pathsep}{programs}"
            workflow = ROOT / ".github" / "workflows" / "lint-shell.yml"
            job = yaml.safe_load(workflow.read_text(encoding="utf-8"))["jobs"]
            subprocess.run(
                ["/bin/bash", "-ec", job["lint-shell"]["steps"][-1]["run"]],
                cwd=checkout,
                env={**os.environ, "PATH": path},
                check=True,
                capture_output=True,
            )
            (read,) = calls()
        self.assertEqual(set(read[2:]), {*shell, "scripts/lint/shell.sh"})


if __name__ == "__main__":
    unittest.main()
