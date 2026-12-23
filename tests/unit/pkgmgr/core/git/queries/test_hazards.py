from __future__ import annotations

import os
import shutil
import unittest

from pkgmgr.core.git.queries import fetch_hazards, push_hazards
from tests.support.git_sandbox import git, isolated_root, origin_and_repo, plant_hook

ELSEWHERE = (
    "git@example.invalid:owner/repo.git",
    "ssh://git@example.invalid:2201/owner/repo.git",
    "https://example.invalid/owner/repo.git",
)


class HazardFixture:
    def setUp(self) -> None:
        self.root = isolated_root(self, {})
        self.origin, self.repo = origin_and_repo(self.root)
        self.marker = os.path.join(self.root, "ran")

    def _url(self, url: str) -> None:
        git(self.repo, "config", "--replace-all", "remote.origin.url", url)


class TestFetchHazards(HazardFixture, unittest.TestCase):
    def test_a_refspec_counts_when_it_writes_outside_the_tracking_refs(self) -> None:
        cases = {
            "+refs/heads/*:refs/remotes/origin/*": None,
            "+refs/pull/*/head:refs/remotes/origin/pr/*": None,
            "refs/heads/main": None,
            "refs/heads/main:": None,
            "^refs/heads/wip": None,
            "+refs/heads/*:refs/heads/*": "refs/heads/*",
            "+refs/tags/*:refs/tags/*": "refs/tags/*",
            "main:copy": "copy",
        }
        for spec, written in cases.items():
            with self.subTest(spec=spec):
                git(self.repo, "config", "--replace-all", "remote.origin.fetch", spec)
                self.assertEqual(
                    fetch_hazards(self.repo),
                    [f"remote.origin.fetch to {written}"] if written else [],
                )

    def test_a_refspec_of_the_global_config_counts_as_well(self) -> None:
        git(
            self.repo,
            "config",
            "--global",
            "remote.origin.fetch",
            "+refs/heads/*:refs/heads/*",
        )

        self.assertEqual(
            fetch_hazards(self.repo), ["remote.origin.fetch to refs/heads/*"]
        )

    def test_switching_off_a_credential_protection_counts(self) -> None:
        git(self.repo, "config", "credential.protectProtocol", "false")
        git(
            self.repo,
            "config",
            "credential.https://example.invalid.sanitizePrompt",
            "false",
        )

        self.assertEqual(
            fetch_hazards(self.repo),
            [
                "credential.protectprotocol",
                "credential.https://example.invalid.sanitizeprompt",
            ],
        )


class TestPushHazards(HazardFixture, unittest.TestCase):
    def _reason(self) -> str:
        return push_hazards(self.repo, ["origin"]).get("origin", "")

    def _here(self) -> tuple[str, ...]:
        home = os.path.join(self.root, "home")
        return (
            self.origin,
            f"file://{self.origin}",
            f"file://localhost{self.origin}",
            f"file://{self.origin.replace('origin', '%6Frigin')}",
            os.path.relpath(self.origin, self.repo),
            os.path.join("~", os.path.relpath(self.origin, home)),
        )

    def test_a_remote_that_runs_nothing_here_is_free(self) -> None:
        for url in (*ELSEWHERE, *self._here()):
            with self.subTest(url=url):
                self._url(url)
                self.assertEqual(push_hazards(self.repo, ["origin"]), {})

    def test_a_hook_is_found_whatever_form_the_url_has(self) -> None:
        plant_hook(self.origin, "pre-receive", self.marker)

        for url in self._here():
            with self.subTest(url=url):
                self._url(url)
                self.assertIn("pre-receive", self._reason())

    def test_a_hook_of_a_checkout_is_found(self) -> None:
        other = os.path.join(self.root, "other")
        git(self.root, "clone", self.origin, other)
        plant_hook(os.path.join(other, ".git"), "post-receive", self.marker)
        self._url(other)

        self.assertIn("post-receive", self._reason())

    def test_config_of_the_receiving_repository_counts(self) -> None:
        for key in (
            "core.hooksPath",
            "core.alternateRefsCommand",
            "hook.probe.command",
        ):
            with self.subTest(key=key):
                git(self.origin, "config", key, "x")
                self.assertIn(key.lower(), self._reason().lower())
                git(self.origin, "config", "--unset", key)

    def test_every_push_url_counts(self) -> None:
        plant_hook(self.origin, "update", self.marker)
        self._url(ELSEWHERE[0])
        git(self.repo, "config", "--add", "remote.origin.pushurl", ELSEWHERE[1])
        git(self.repo, "config", "--add", "remote.origin.pushurl", self.origin)

        self.assertIn("update", self._reason())

    def test_only_the_named_repository_vouches_for_itself(self) -> None:
        hooked = f"{self.origin} "
        shutil.copytree(self.origin, hooked)
        plant_hook(hooked, "pre-receive", self.marker)
        inside, outside = (
            os.path.join(parent, "plain") for parent in (self.repo, self.root)
        )
        os.makedirs(inside)
        os.makedirs(outside)
        shutil.copytree(hooked, f"{inside}.git")

        for url in (hooked, inside, outside, os.path.join(self.root, "missing")):
            with self.subTest(url=url):
                self._url(url)
                self.assertTrue(self._reason())

    def test_a_remote_without_a_url_is_refused(self) -> None:
        git(self.repo, "config", "remote.bare.fetch", "+refs/heads/*:refs/remotes/b/*")

        self.assertEqual(list(push_hazards(self.repo, ["origin", "bare"])), ["bare"])

    def test_a_fetch_hazard_holds_every_remote(self) -> None:
        git(self.repo, "config", "core.sshCommand", "false")

        self.assertEqual(
            push_hazards(self.repo, ["origin", "backup"]),
            dict.fromkeys(
                ("origin", "backup"), "repository config sets core.sshcommand"
            ),
        )


if __name__ == "__main__":
    unittest.main()
