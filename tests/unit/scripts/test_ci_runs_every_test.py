from __future__ import annotations

import os
import re
import subprocess
import tempfile
import unittest
from itertools import chain, product
from pathlib import Path

import yaml

from tests.support.programs import needs_programs

ROOT = Path(__file__).resolve().parents[3]
WORKFLOWS = ROOT / ".github" / "workflows"
STARTS_TESTS = re.compile(
    r"^(?:PKGMGR_DISTRO=\S+ )?(?:make|bash scripts/test)[ /]test-[^;&|\n]+$",
    re.MULTILINE,
)
FAKE_PROGRAMS = Path(__file__).with_name("fake_programs")
NEWEST_PYTHON = "3.x"
SKIPS_A_TESTED_TREE = "${{ !cancelled() && !needs.tested-before.outputs.tree }}"


def workflow(name: str) -> dict:
    return yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))


def called_workflows() -> dict[str, dict]:
    """
    Returns:
        The jobs of each test workflow, by the name of the job of ci.yml that
        calls it.
    """
    calls = {
        name: Path(job.get("uses", ""))
        for name, job in workflow("ci.yml")["jobs"].items()
    }
    return {
        name: workflow(path.name)["jobs"]
        for name, path in calls.items()
        if path.name.startswith("test-")
    }


def machines(job: dict) -> list[dict[str, str]]:
    """
    Args:
        job: a job of a workflow.

    Returns:
        The matrix values of each machine that it starts.
    """
    matrix = dict(job.get("strategy", {}).get("matrix", {}))
    single = matrix.pop("include", [])
    return [dict(zip(matrix, values)) for values in product(*matrix.values())] + single


def silences(part: dict) -> list[str]:
    """
    Args:
        part: a job or one of its steps.

    Returns:
        Its settings by which a red or missing test would stay unseen.
    """
    found = []
    if "if" in part and part["if"] != SKIPS_A_TESTED_TREE:
        found.append("a condition of its own")
    if "continue-on-error" in part and part["continue-on-error"] is not False:
        found.append("continue-on-error")
    return found


def switched_off(job: dict) -> list[str]:
    """
    Args:
        job: a job of a workflow.

    Returns:
        What keeps one of its tests from running or from turning the run red.
    """
    parts = [job, *job["steps"]] if "steps" in job else [job]
    found = [one for part in parts for one in silences(part)]
    has_matrix = "strategy" in job and "matrix" in job["strategy"]
    if has_matrix and "exclude" in job["strategy"]["matrix"]:
        found.append("exclude in the matrix")
    return found


def jobs_that_test() -> dict[str, dict]:
    """
    Returns:
        Each job of ci.yml that calls a test workflow and each job of these
        workflows, by the name of the file and of the job.
    """
    called = called_workflows()
    calls = workflow("ci.yml")["jobs"]
    jobs = {f"ci.yml {name}": calls[name] for name in called}
    for name, its in called.items():
        jobs.update({f"{name}.yml {job}": settings for job, settings in its.items()})
    return jobs


def e2e_jobs() -> list[tuple[str, str]]:
    """
    Returns:
        The distribution and the folder of each end-to-end job, the folder empty
        when the job runs all of them.
    """
    job = workflow("test-e2e.yml")["jobs"]["test-e2e"]
    return [(values["distro"], values.get("folder", "")) for values in machines(job)]


def filled(shell: str, values: dict[str, str]) -> str:
    """
    Args:
        shell: the shell code of a step.
        values: the matrix values of its machine.

    Returns:
        The code that this machine runs.
    """
    return re.sub(r"\$\{\{ matrix\.(\w+) \}\}", lambda name: values[name[1]], shell)


class CiRunsEveryTestTests(unittest.TestCase):
    def _started(self, command: str, given: dict[str, object]) -> list[str]:
        """
        Args:
            command: the shell code of a step.
            given: its environment.

        Returns:
            The test folders that it starts, sorted. It fails when a skip there
            would stay green.
        """
        with tempfile.TemporaryDirectory() as scratch:
            started = Path(scratch, "started")
            started.touch()
            env = {"TESTS_MUST_RUN": "", "E2E_FOLDER": "", "NIX_CONFIG": "", **given}
            for program in ("docker", "python3"):
                self.assertTrue(os.access(FAKE_PROGRAMS / program, os.X_OK), program)
            subprocess.run(
                ["bash", "-ec", command],
                cwd=ROOT,
                env={
                    **os.environ,
                    **{name: str(value) for name, value in env.items()},
                    "PATH": f"{FAKE_PROGRAMS}:{os.environ['PATH']}",
                    "STARTED": str(started),
                },
                check=True,
                capture_output=True,
            )
            return sorted(started.read_text(encoding="utf-8").splitlines())

    def _e2e(self, distro: str, folder: str) -> list[str]:
        given = {"PKGMGR_DISTRO": distro, "E2E_FOLDER": folder}
        return self._started(
            "bash scripts/test/test-e2e.sh", {**given, "TEST_PATTERN": "test_*.py"}
        )

    def test_the_jobs_of_a_distribution_run_all_its_suites_once(self) -> None:
        installers = ROOT / "scripts" / "installation"
        distros = {path.name for path in installers.iterdir() if path.is_dir()}
        jobs = e2e_jobs()
        self.assertEqual({distro for distro, _ in jobs}, distros)
        for distro in sorted(distros):
            with self.subTest(distro=distro):
                parts = [self._e2e(*job) for job in jobs if job[0] == distro]
                self.assertEqual(sorted(chain(*parts)), self._e2e(distro, ""))

    def _started_by(self, job: dict, values: dict[str, str]) -> set[str]:
        """
        Args:
            job: a job of a workflow.
            values: the matrix values of one of its machines.

        Returns:
            The test folders that this machine starts.
        """
        started = set()
        for step in job["steps"]:
            for command in STARTS_TESTS.findall(filled(step.get("run", ""), values)):
                started.update(self._started(command, step.get("env", {})))
        return started - {"first start"}

    @needs_programs("make")
    def test_a_job_runs_every_folder_that_holds_tests(self) -> None:
        jobs = dict(chain(*(jobs.items() for jobs in called_workflows().values())))
        del jobs["test-python"]
        started = set()
        for job in jobs.values():
            started.update(*(self._started_by(job, one) for one in machines(job)))
        tests = [path.relative_to(ROOT) for path in ROOT.glob("tests/**/test_*.py")]
        self.assertEqual(
            {Path(*path.parent.parts[:2]) for path in tests},
            {Path(*Path(folder).parts[:2]) for folder in started},
        )

    def test_the_oldest_and_the_newest_python_run_both_suites(self) -> None:
        settings = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        (oldest,) = re.findall(r'\nrequires-python = ">=([\d.]+)"', settings)
        job = workflow("test-unit.yml")["jobs"]["test-python"]
        for python in (oldest, NEWEST_PYTHON):
            with self.subTest(python=python):
                its = [one for one in machines(job) if one["python"] == python]
                started = set().union(*(self._started_by(job, one) for one in its))
                self.assertEqual(started, {"tests/unit", "tests/integration"})

    def test_no_test_job_is_switched_off(self) -> None:
        silenced = {name: switched_off(job) for name, job in jobs_that_test().items()}
        self.assertEqual({name: found for name, found in silenced.items() if found}, {})

    def test_each_way_to_switch_a_test_off_is_reported(self) -> None:
        step = {"run": "make test-unit"}
        for job in (
            {"if": False},
            {"if": "${{ false && true }}"},
            {"if": "github.event_name == 'never'"},
            {"continue-on-error": True},
            {"continue-on-error": "${{ matrix.experimental }}"},
            {"steps": [{**step, "if": "github.event_name == 'push'"}]},
            {"steps": [{**step, "continue-on-error": True}]},
            {"strategy": {"matrix": {"exclude": [{"python": "3.9"}]}}},
        ):
            with self.subTest(job=job):
                self.assertEqual(len(switched_off(job)), 1)

    def test_the_skip_of_a_tested_tree_is_not_reported(self) -> None:
        job = {
            "if": SKIPS_A_TESTED_TREE,
            "continue-on-error": False,
            "strategy": {"matrix": {"distro": ["arch"]}},
            "steps": [{"run": "make test-unit"}],
        }
        self.assertEqual(switched_off(job), [])

    def test_the_gate_and_ruff_come_from_one_release_of_quality(self) -> None:
        gate = workflow("ci.yml")["jobs"]["quality"]["env"]["QUALITY_REV"]
        (ruff,) = workflow("lint-python.yml")["jobs"].values()
        self.assertEqual(ruff["uses"].rpartition("@")[2], gate)

    def test_the_tree_is_remembered_after_every_test_job(self) -> None:
        needs = workflow("ci.yml")["jobs"]["remember-tree"]["needs"]
        self.assertEqual(set(needs), set(called_workflows()))


if __name__ == "__main__":
    unittest.main()
