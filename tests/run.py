from __future__ import annotations

import fnmatch
import importlib.util
import os
import sys
import unittest
from pathlib import Path

TEST_FILES = "test_*.py"
SKIPPED_MODULE = "unittest.loader.ModuleSkipped."


class CountingResult(unittest.TextTestResult):
    passed = 0

    def addSuccess(self, test: unittest.TestCase) -> None:
        super().addSuccess(test)
        self.passed += 1


def collected_modules(suite: unittest.TestSuite) -> set[str]:
    """
    Args:
        suite: the tests to run.

    Returns:
        The name of each module that holds one of them.
    """
    found: set[str] = set()
    for one in suite:
        if isinstance(one, unittest.TestSuite):
            found |= collected_modules(one)
        else:
            found.add(type(one).__module__)
    return found


class NamingRunner(unittest.TextTestRunner):
    resultclass = CountingResult

    def run(self, test: unittest.TestSuite) -> unittest.TestResult:
        """
        Args:
            test: the tests to run.

        Returns:
            Their result, after its skipped tests were named with the reason,
            with the modules of the tests in `modules`.
        """
        modules = collected_modules(test)
        result = super().run(test)
        result.modules = modules
        self.stream.writeln(f"Skipped tests: {len(result.skipped)}")
        for skipped, reason in result.skipped:
            self.stream.writeln(f"  {skipped.id()}: {reason}")
        return result


def on_disk(start: str) -> tuple[list[str], list[str]]:
    """
    Args:
        start: the folder to look into, with all below it.

    Returns:
        The Python files, and the folders that this user cannot read.
    """
    closed: list[str] = []
    paths = [
        os.path.join(folder, name)
        for folder, _, names in os.walk(
            start, onerror=lambda error: closed.append(error.filename)
        )
        for name in fnmatch.filter(names, "*.py")
    ]
    return paths, [path for path in closed if os.path.basename(path) != "__pycache__"]


def in_packages(path: str, start: str) -> bool:
    """
    Args:
        path: a file below start.
        start: the folder in which unittest looked for tests.

    Returns:
        Whether every folder between the two holds an __init__.py, without which
        unittest does not look into it.
    """
    folder = os.path.dirname(os.path.relpath(path, start))
    while folder:
        if not os.path.isfile(os.path.join(start, folder, "__init__.py")):
            return False
        folder = os.path.dirname(folder)
    return True


def misnamed(name: str) -> bool:
    """
    Args:
        name: the name of a Python file below a test folder.

    Returns:
        Whether it is named like a test, but not as the Makefile and CI look for
        one, so that not every run finds it.
    """
    return "test" in name.lower() and not fnmatch.fnmatch(name, TEST_FILES)


def not_run(path: str, start: str, pattern: str, collected: set[str]) -> bool:
    """
    Args:
        path: a Python file below start.
        start: the folder in which unittest looked for tests.
        pattern: the names of the test files of this run.
        collected: the real paths of the modules that hold a test of this run.

    Returns:
        Whether it is a test file of this run without a test in it, or one that
        is named like a test but that this run does not look for.
    """
    name = os.path.basename(path)
    if fnmatch.fnmatch(name, pattern):
        real = os.path.realpath(path)
        return real not in collected or not in_packages(path, start)
    return misnamed(name)


def skipped_at_import(result: unittest.TestResult) -> list[Path]:
    """
    Args:
        result: of a run.

    Returns:
        The file of each module that skipped itself while unittest imported it,
        for a package its folder.
    """
    names = [
        test.id()[len(SKIPPED_MODULE) :]
        for test, _ in result.skipped
        if test.id().startswith(SKIPPED_MODULE)
    ]
    sources = [Path(importlib.util.find_spec(name).origin).resolve() for name in names]
    return [
        source.parent if source.name == "__init__.py" else source for source in sources
    ]


def files_of(modules: set[str]) -> set[str]:
    """
    Args:
        modules: names of imported modules.

    Returns:
        The real path of each of them that comes from a file.
    """
    present = [sys.modules[name] for name in modules if name in sys.modules]
    sources = [module.__file__ for module in present if hasattr(module, "__file__")]
    return {os.path.realpath(source) for source in sources if source}


def passed_over(
    start: str, pattern: str, result: unittest.TestResult, narrowed: bool
) -> list[str]:
    """
    Args:
        start: the folder in which unittest looked for tests.
        pattern: the names of the test files.
        result: of the run, with the modules of its tests.
        narrowed: whether single tests were picked, so that an imported file
            counts as read.

    Returns:
        The test files below start whose tests did not run and were not skipped,
        and the folders that this user cannot read. unittest says nothing about
        either.
    """
    files, closed = on_disk(start)
    collected = files_of(set(sys.modules) if narrowed else result.modules)
    skipped = skipped_at_import(result)
    return closed + [
        path
        for path in files
        if not_run(path, start, pattern, collected)
        and not any(Path(path).resolve().is_relative_to(place) for place in skipped)
    ]


def main() -> int:
    """
    Returns:
        0 when at least one test passed, none failed and no test file was passed
        over, else 1. With TESTS_MUST_RUN in the environment a skipped test
        counts as failed.
    """
    program = unittest.main(module=None, testRunner=NamingRunner, exit=False)
    result = program.result
    discovered = "start" in vars(program)
    narrowed = bool(program.testNamePatterns)
    unseen = (
        passed_over(program.start, program.pattern, result, narrowed)
        if discovered
        else []
    )
    for path in unseen:
        print(f"Not read, so its tests did not run: {path}", file=sys.stderr)
    if unseen or not result.wasSuccessful():
        return 1
    if not result.passed:
        print("No test ran. Check the folder and the pattern.", file=sys.stderr)
        return 1
    if result.skipped and os.environ.get("TESTS_MUST_RUN"):
        print("Every test has to run here, but some were skipped.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
