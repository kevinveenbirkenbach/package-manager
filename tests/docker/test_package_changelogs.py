from __future__ import annotations

import re
import subprocess
import unittest
from pathlib import Path

from pkgmgr.actions.changelog.form import GROUPS, PEOPLE
from tests.integration.release.sources.archive._case import (
    DEBIAN,
    DEBIAN_TEXT,
    SPEC,
    SPEC_TEXT,
    ArchiveCase,
)
from tests.support.programs import needs_programs

DOCKERFILE = Path(__file__).parents[2] / "Dockerfile"
POINT = "- [First](https://example.org): a point"
TEXT = "\n\n".join(
    [
        "Every group stands in this release.",
        *(
            f"{title}:\n\n{POINT}\n- Second: a point\n  that goes on"
            for title in GROUPS
            if title != PEOPLE
        ),
        f"{PEOPLE}:\n\n{POINT}",
    ]
)


@needs_programs("docker")
class PackageToolTests(ArchiveCase):
    def setUp(self) -> None:
        super().setUp()
        self.released_before(8)
        self.write({DEBIAN: DEBIAN_TEXT, SPEC: SPEC_TEXT})
        code, out = self.release_with(TEXT)
        self.assertEqual(code, 0, out)

    def _read_with(self, distribution: str, *command: str) -> list[str]:
        """
        Args:
            distribution: a stage of the Dockerfile, whose base image has the tools.
            command: what runs there, in the checkout.

        Returns:
            The lines it printed; a warning of it fails the test.
        """
        stage = rf"(?m)^FROM (\S+) AS {distribution}$"
        image = re.search(stage, DOCKERFILE.read_text(encoding="utf-8"))[1]
        ran = subprocess.run(
            [
                *("docker", "run", "--rm", "--network", "none"),
                *("--env", "LC_ALL=C.UTF-8", "--volume", f"{self.repo}:/w:ro"),
                *("--workdir", "/w", "--entrypoint", command[0], image),
                *command[1:],
            ],
            capture_output=True,
            encoding="utf-8",
            check=True,
        )
        self.assertNotIn("warning", ran.stderr)
        return ran.stdout.splitlines()

    def test_the_debian_tools_read_the_text_line_by_line(self) -> None:
        for distribution in ("debian", "ubuntu"):
            with self.subTest(distribution=distribution):
                lines = self._read_with(
                    distribution, "dpkg-parsechangelog", "-l", DEBIAN, "-S", "Changes"
                )

                head = lines.index("proj (0.8.1-1) unstable; urgency=medium")
                body = [line.removeprefix("  ") for line in lines[head + 2 :]]
                read = ["" if line == "." else line for line in body]
                self.assertEqual(read, TEXT.split("\n"))

    def test_the_rpm_tools_read_the_text_line_by_line(self) -> None:
        wanted = [f"- {line}" if line else line for line in TEXT.split("\n")]
        for distribution in ("centos", "fedora"):
            with self.subTest(distribution=distribution):
                lines = self._read_with(
                    distribution, "rpmspec", "-q", "--qf", "[%{CHANGELOGTEXT}\n]", SPEC
                )

                self.assertEqual(lines[: len(wanted)], wanted)
                self.assertEqual(lines[len(wanted) :], ["- Old"])


if __name__ == "__main__":
    unittest.main()
