from __future__ import annotations

import io
import os
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from pkgmgr.actions.proxy import exec_proxy_command
from tests.support.git_sandbox import isolated_root


class ExecProxyCommandTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(isolated_root(self, {}))
        self.bin = self.root / "bin"
        self.bin.mkdir()
        os.environ["PATH"] = f"{self.bin}{os.pathsep}{os.environ['PATH']}"
        self.entries = [self._entry("one"), self._entry("two")]

    def _entry(self, name: str) -> dict[str, str]:
        (self.root / "base" / "host" / "owner" / name).mkdir(parents=True)
        return {"provider": "host", "account": "owner", "repository": name}

    def _stub(self, name: str, body: str) -> None:
        script = self.bin / name
        script.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
        script.chmod(0o755)

    def _run(self, prefix: str, command: str, *extra: str, preview: bool = False):
        out, err = io.StringIO(), io.StringIO()
        code = 0
        with redirect_stdout(out), redirect_stderr(err):
            try:
                exec_proxy_command(
                    prefix,
                    self.entries,
                    str(self.root / "base"),
                    self.entries,
                    command,
                    list(extra),
                    preview,
                )
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue(), err.getvalue()

    def _received(self, name: str) -> list[str]:
        folder = self.root / "base" / "host" / "owner" / name
        self.assertEqual([entry.name for entry in folder.iterdir()], ["received"])
        return (folder / "received").read_text(encoding="utf-8").splitlines()

    def test_every_argument_arrives_as_it_was_given(self) -> None:
        self._stub("git", 'printf "%s\\n" "$@" > received')
        words = ["-m", "my message", "notes;touch pwned", "$HOME", "*", "it's"]

        code, _, _ = self._run("git", "commit", *words)

        self.assertEqual(code, 0)
        self.assertEqual(self._received("one"), ["commit", *words])
        self.assertEqual(self._received("two"), ["commit", *words])

    def test_a_prefix_of_two_words_is_a_program_and_its_subcommand(self) -> None:
        self._stub("docker", 'printf "%s\\n" "$@" > received')

        self._run("docker compose", "up", "-d")

        self.assertEqual(self._received("one"), ["compose", "up", "-d"])

    def test_the_preview_shows_a_line_that_can_be_pasted_into_a_shell(self) -> None:
        self._stub("git", "touch ran")

        code, out, _ = self._run("git", "commit", "-m", "my message", preview=True)

        self.assertEqual(code, 0)
        self.assertIn("git commit -m 'my message'", out)
        self.assertEqual(list(self.root.glob("base/**/ran")), [])

    def test_a_missing_program_fails_in_every_repository_like_in_a_shell(self) -> None:
        os.environ["PATH"] = str(self.bin)

        code, out, err = self._run("docker", "build")

        self.assertEqual(code, 127)
        self.assertIn("one failed with exit code 127", out)
        self.assertIn("two failed with exit code 127", out)
        self.assertIn("docker", err)

    def test_a_program_killed_by_a_signal_fails_the_command(self) -> None:
        self._stub("docker", "kill -9 $$")

        code, out, _ = self._run("docker", "build")

        self.assertEqual(code, 137)
        self.assertIn("one failed with exit code 137", out)


if __name__ == "__main__":
    unittest.main()
