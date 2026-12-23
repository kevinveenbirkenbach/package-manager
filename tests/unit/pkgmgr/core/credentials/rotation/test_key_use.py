from __future__ import annotations

import json
import re
import tempfile
from datetime import timedelta
from pathlib import Path
from unittest import TestCase, main

from pkgmgr.core.credentials.rotation import RotateOptions, Rotation, StateStore
from pkgmgr.core.credentials.rotation.io import RunResult

from .fakes import NOW, FakeIO, assert_never_leaked

OPENAI = ("pkgmgr:openai", "api.openai.com|-")
PYPI = ("pkgmgr:pypi", "pypi.org|-")
PYPI_PREVIOUS = ("pkgmgr:pypi_previous", "pypi.org|-")
OLD = "old-not-a-secret"
NEW = "new-not-a-secret"
WORKS = re.compile(r"\bworks\b")


class KeyUseCase(TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def rotation(self, io: FakeIO) -> Rotation:
        folder = tempfile.mkdtemp(dir=self.tmp)
        return Rotation(io, StateStore(Path(folder) / "credentials.json"))


class TestPastedKey(KeyUseCase):
    def test_the_stored_value_is_refused_before_anything_is_stored(self) -> None:
        for name, target, entry in (("llm", "openai", OPENAI), ("pypi", None, PYPI)):
            with self.subTest(name=name):
                io = FakeIO(secrets=[OLD], keyring={entry: OLD})
                rotation = self.rotation(io)
                self.assertEqual(rotation.start(name, target, RotateOptions()), 1)
                self.assertEqual(io.keyring, {entry: OLD})
                self.assertFalse(rotation.store.path.exists())
                assert_never_leaked(self, io, OLD)

    def test_a_forced_restart_refuses_the_value_it_replaces(self) -> None:
        io = FakeIO(secrets=[NEW, OLD], keyring={PYPI: OLD})
        rotation = self.rotation(io)
        self.assertEqual(rotation.start("pypi", None, RotateOptions()), 0)
        self.assertEqual(rotation.start("pypi", None, RotateOptions(force=True)), 1)
        self.assertEqual(io.keyring, {PYPI: NEW, PYPI_PREVIOUS: OLD})


class TestTriedKey(KeyUseCase):
    def test_a_key_the_provider_rejects_stays_unverified(self) -> None:
        for provider in ("openai", "anthropic"):
            with self.subTest(provider=provider):
                io = FakeIO(secrets=[NEW], http_code=401)
                rotation = self.rotation(io)
                key = f"llm:{provider}"
                self.assertEqual(rotation.start("llm", provider, RotateOptions()), 1)
                self.assertIsNone(rotation.store.get(key)["verified_at"])
                io.clock += timedelta(days=2)
                self.assertEqual(rotation.complete("llm", provider, RotateOptions()), 1)
                self.assertTrue(rotation.store.get(key)["pending"])

    def test_only_an_answer_that_proves_nothing_names_a_way_to_finish(self) -> None:
        for status, named in ((401, False), (403, True)):
            with self.subTest(status=status):
                io = FakeIO(secrets=[NEW], http_code=status)
                rotation = self.rotation(io)
                self.assertEqual(rotation.start("llm", "openai", RotateOptions()), 1)
                hinted = any("complete --force" in text for text in io.said)
                self.assertEqual(hinted, named)

    def test_a_key_is_tried_over_https_in_a_header_only(self) -> None:
        for provider in ("openai", "anthropic"):
            with self.subTest(provider=provider):
                io = FakeIO(secrets=[NEW])
                rotation = self.rotation(io)
                self.assertEqual(rotation.start("llm", provider, RotateOptions()), 0)
                [(url, login)] = io.http
                [headers] = io.http_headers
                self.assertTrue(url.startswith("https://"))
                self.assertNotIn(NEW, url)
                self.assertIsNone(login)
                self.assertTrue(any(NEW in value for value in headers.values()))
                self.assertTrue(any(WORKS.search(text) for text in io.said))
                assert_never_leaked(self, io, NEW, rotation.store.path)

    def test_a_key_nothing_tried_is_never_said_to_work(self) -> None:
        cases = (
            ("llm", "openrouter", RotateOptions()),
            ("pypi", None, RotateOptions()),
            ("github-secret", "X_TOKEN", RotateOptions(repos=("o/a",))),
        )
        listed = [{"name": "X_TOKEN", "updatedAt": NOW.isoformat()}]
        for name, target, options in cases:
            with self.subTest(name=name, target=target):
                io = FakeIO(
                    secrets=[NEW],
                    responses={
                        ("gh", "secret", "list"): RunResult(0, json.dumps(listed))
                    },
                )
                rotation = self.rotation(io)
                self.assertEqual(rotation.start(name, target, options), 0)
                self.assertEqual(rotation.verify(name, target, options), 0)
                self.assertEqual(io.http, [])
                self.assertFalse([text for text in io.said if WORKS.search(text)])
                self.assertIn("nothing tried", io.said[-1])


if __name__ == "__main__":
    main()
