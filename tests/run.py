from __future__ import annotations

import fnmatch
import os
import sys
import unittest


class CountingResult(unittest.TextTestResult):
    passed = 0

    def addSuccess(self, test: unittest.TestCase) -> None:
        super().addSuccess(test)
        self.passed += 1


class NamingRunner(unittest.TextTestRunner):
    resultclass = CountingResult

    def run(self, test: unittest.TestSuite) -> unittest.TestResult:
        """
        Args:
            test: the tests to run.

        Returns:
            Their result, after its skipped tests were named with the reason.
        """
        result = super().run(test)
        self.stream.writeln(f"Skipped tests: {len(result.skipped)}")
        for skipped, reason in result.skipped:
            self.stream.writeln(f"  {skipped.id()}: {reason}")
        return result


def on_disk(start: str, pattern: str) -> tuple[list[str], list[str]]:
    """
    Args:
        start: the folder to look into, with all below it.
        pattern: the names of the test files.

    Returns:
        The test files, and the folders that this user cannot read.
    """
    closed: list[str] = []
    paths = [
        os.path.join(folder, name)
        for folder, _, names in os.walk(
            start, onerror=lambda error: closed.append(error.filename)
        )
        for name in fnmatch.filter(names, pattern)
    ]
    return (
        [path for path in paths if path.endswith(".py")],
        [path for path in closed if os.path.basename(path) != "__pycache__"],
    )


def passed_over(start: str, pattern: str) -> list[str]:
    """
    Args:
        start: the folder in which unittest looked for tests.
        pattern: the names of the test files.

    Returns:
        The test files below it that were not loaded, and the folders that this
        user cannot read. unittest says nothing about either.
    """
    files, closed = on_disk(start, pattern)
    modules = list(sys.modules.values())
    sources = [getattr(module, "__file__", None) for module in modules]
    loaded = {os.path.realpath(source) for source in sources if source}
    return closed + [path for path in files if os.path.realpath(path) not in loaded]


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
    unseen = passed_over(program.start, program.pattern) if discovered else []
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
