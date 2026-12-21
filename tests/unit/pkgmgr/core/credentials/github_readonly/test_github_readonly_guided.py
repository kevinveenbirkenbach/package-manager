from __future__ import annotations

import os
import pty
import unittest

from pkgmgr.core.credentials.github_readonly.guided import TOKEN_URL
from pkgmgr.core.credentials.github_readonly.write_probes import WRITE_PROBES
from tests.unit.pkgmgr.core.credentials.github_readonly.github_readonly_fixture import (
    AGENT,
    OPERATOR,
    OWNER,
    REPO,
    GithubReadonlyCase,
    probe_route,
    read_jsonl,
    sha256,
)

WRITABLE = "github_pat_" + "W" * 40
PROBE = WRITE_PROBES[0]


class TestGuidedSetup(GithubReadonlyCase):
    def guided(self, *pastes: str):
        """
        Args:
            pastes: the lines typed into the terminal, in order.

        Returns:
            The finished setup, run with a pseudo terminal as stdin.
        """
        master, terminal = pty.openpty()
        self.addCleanup(os.close, master)
        try:
            os.write(master, "".join(f"{paste}\n" for paste in pastes).encode())
            done = self.run_cli("setup", "--owner", OWNER, stdin=terminal)
        finally:
            os.close(terminal)
        self.assert_no_secret(done, AGENT, WRITABLE, OPERATOR)
        return done

    def hosts(self) -> str:
        return (self.owner_dir / "hosts.yml").read_text(encoding="utf-8")

    def test_a_malformed_paste_is_explained_and_asked_again(self):
        done = self.guided("not-a-token", AGENT)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("does not look like a token", done.stdout)
        self.assertIn("2 tries left", done.stdout)
        self.assertIn(f"Stored. Checking {OWNER} now:", done.stdout)
        self.assertRegex(done.stdout.splitlines()[-1], r"^OK\s+ready")
        self.assertEqual(read_jsonl(self.browser), [{"url": TOKEN_URL}])
        self.assertIn(AGENT, self.hosts())
        self.assertIn("input hidden", done.stderr)

    def test_a_key_that_can_write_is_named_and_a_repaste_is_stored(self):
        writable = {probe_route(PROBE, REPO): {"status": 422}}
        self.state["https_per_token"] = {sha256(f"token {WRITABLE}"): writable}
        done = self.guided(WRITABLE, AGENT)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn(f"lacks write permission for {PROBE.name}.", done.stdout)
        self.assertIn("different key from the clipboard", done.stdout)
        self.assertIn(AGENT, self.hosts())
        self.assertNotIn(WRITABLE, self.hosts())

    def test_three_failed_pastes_store_nothing(self):
        done = self.guided("x", "", "ghx_nope")
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn("No tries left.", done.stdout)
        self.assertIn("Nothing was stored.", done.stdout)
        self.assertFalse(self.store.exists())
        self.assertEqual(self.http_requests(), [])


if __name__ == "__main__":
    unittest.main()
