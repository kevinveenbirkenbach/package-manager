from __future__ import annotations

import getpass
import io
import sys
import tempfile
import unittest
import warnings
from pathlib import Path
from typing import Any
from unittest.mock import patch

from pkgmgr.actions.repository.configure.declaration import DeclarationError
from pkgmgr.actions.repository.configure.live import LiveError, gh_secret_set
from pkgmgr.actions.repository.configure.secrets import (
    Delivery,
    Rotation,
    check_rotation,
    deliveries,
    one_stdin_reader,
    read_value,
)
from pkgmgr.actions.repository.configure.sources import SourcePolicy

from .fake_gh import FORBIDDEN, GITHUB_ORIGIN, FakeGh, Result

ANYWHERE = SourcePolicy((), (Path("/"),))

ENV = "repos/o/r/environments/updater"
DECLARATION: dict[str, Any] = {
    "secrets": [{"name": "TOKEN", "source": "prompt"}],
    "environments": [
        {
            "name": "updater",
            "secrets": [
                {"name": "TOKEN", "source": "prompt"},
                {"name": "KEY", "source": "file", "path": "/k.pem"},
            ],
        }
    ],
}
ROUTES: dict[str, Any] = {
    "repos/o/r/actions/secrets": {"secrets": [{"name": "TOKEN"}]},
    ENV: {},
    f"{ENV}/secrets": {"secrets": [{"name": "token"}, {"name": "KEY"}]},
}


def _rotation(*selectors: str) -> Rotation:
    return Rotation(selectors, False)


def _read_value(write: Delivery) -> str:
    return read_value(write, ANYWHERE)


class TestDeliveries(unittest.TestCase):
    def _plan(
        self, declaration: dict, waiting: frozenset[str], **changes: Any
    ) -> tuple[list[tuple[str | None, str]], list[str]]:
        routes = {**ROUTES, **changes}
        with patch("subprocess.run", FakeGh(routes, GITHUB_ORIGIN)):
            writes, held = deliveries(declaration, "o/r", _rotation(), waiting)
        names = [(write.environment, write.item["name"]) for write in writes]
        return names, [part for part, _ in held]

    def _writes(
        self, declaration: dict, rotation: Rotation, **changes: Any
    ) -> list[tuple[str | None, str]]:
        routes = {**ROUTES, **changes}
        with patch("subprocess.run", FakeGh(routes, GITHUB_ORIGIN)):
            writes, _ = deliveries(declaration, "o/r", rotation, frozenset())
        return [(write.environment, write.item["name"]) for write in writes]

    def test_unreadable_scope_holds_only_itself(self) -> None:
        writes, held = self._plan(
            DECLARATION,
            frozenset(),
            **{
                "repos/o/r/actions/secrets": {"secrets": []},
                f"{ENV}/secrets": FORBIDDEN,
            },
        )
        self.assertEqual(writes, [(None, "TOKEN")])
        self.assertEqual(held, ["environments[updater].secrets"])

    def test_secrets_of_a_waiting_environment_are_held_unread(self) -> None:
        writes, held = self._plan(DECLARATION, frozenset({"updater"}), **{ENV: None})
        self.assertEqual((writes, held), ([], ["environments[updater].secrets"]))

    def test_rotating_a_held_scope_is_a_live_error(self) -> None:
        cases = (
            (frozenset({"updater"}), {ENV: None}),
            (frozenset(), {f"{ENV}/secrets": FORBIDDEN}),
        )
        for waiting, routes in cases:
            fake = FakeGh({**ROUTES, **routes}, GITHUB_ORIGIN)
            with (
                self.subTest(waiting=waiting),
                patch("subprocess.run", fake),
                self.assertRaises(LiveError),
            ):
                deliveries(DECLARATION, "o/r", _rotation("updater:KEY"), waiting)

    def test_only_one_kept_write_may_read_stdin(self) -> None:
        first = Delivery(None, {"name": "A", "source": "stdin"})
        for second in (
            {"name": "B", "source": "stdin"},
            {"name": "B", "source": "file"},
        ):
            with (
                self.subTest(second),
                self.assertRaisesRegex(LiveError, "only one secret per run"),
            ):
                one_stdin_reader([first, Delivery(None, second)])

    def test_secrets_present_by_name_are_not_sent_again(self) -> None:
        self.assertEqual(self._writes(DECLARATION, _rotation()), [])

    def test_missing_secrets_are_sent(self) -> None:
        writes = self._writes(
            DECLARATION,
            _rotation(),
            **{f"{ENV}/secrets": {"secrets": [{"name": "KEY"}]}},
        )
        self.assertEqual(writes, [("updater", "TOKEN")])

    def test_environment_not_created_yet_sends_all_its_secrets(self) -> None:
        writes = self._writes(DECLARATION, _rotation(), **{ENV: None})
        self.assertEqual(writes, [("updater", "TOKEN"), ("updater", "KEY")])

    def test_rotate_selects_by_name_and_scope(self) -> None:
        cases = (
            (_rotation("TOKEN"), [(None, "TOKEN"), ("updater", "TOKEN")]),
            (_rotation("updater:TOKEN"), [("updater", "TOKEN")]),
            (_rotation(":TOKEN"), [(None, "TOKEN")]),
            (
                Rotation((), True),
                [(None, "TOKEN"), ("updater", "TOKEN"), ("updater", "KEY")],
            ),
        )
        for rotation, expected in cases:
            with self.subTest(rotation):
                self.assertEqual(self._writes(DECLARATION, rotation), expected)

    def test_unknown_rotate_selector_is_a_declaration_error(self) -> None:
        for selector in ("OTHER", "other:TOKEN", ":KEY"):
            with self.subTest(selector), self.assertRaises(DeclarationError):
                check_rotation(DECLARATION, _rotation(selector))


class TestReadValue(unittest.TestCase):
    def _write(self, **item: Any) -> Delivery:
        return Delivery(None, {"name": "S", **item})

    def test_prompt_reads_hidden(self) -> None:
        with patch("getpass.getpass", return_value="v1") as prompt:
            self.assertEqual(_read_value(self._write(source="prompt")), "v1")
        prompt.assert_called_once()

    def test_a_prompt_prints_control_characters_escaped(self) -> None:
        with (
            patch("getpass.getpass", side_effect=EOFError) as hidden,
            patch("builtins.input", side_effect=EOFError) as shown,
        ):
            for source in ("prompt", "file"):
                with self.assertRaises(LiveError):
                    _read_value(Delivery("e\x1b[2K", {"name": "S", "source": source}))
        for asked in (hidden, shown):
            self.assertIn("e\\x1b[2K", asked.call_args.args[0])

    def test_prompt_without_a_terminal_never_reads_stdin(self) -> None:
        def fallback(_prompt: str) -> str:
            warnings.warn("no terminal", getpass.GetPassWarning, stacklevel=1)
            return sys.stdin.read()

        with (
            patch("getpass.getpass", side_effect=fallback),
            patch("sys.stdin", io.StringIO("other secret\n")) as stdin,
            self.assertRaises(LiveError),
        ):
            _read_value(self._write(source="prompt"))
        self.assertEqual(stdin.tell(), 0)

    def test_stdin_at_a_terminal_is_refused_unread(self) -> None:
        class Terminal(io.StringIO):
            def isatty(self) -> bool:
                return True

        with (
            patch("sys.stdin", Terminal("typed secret\n")) as stdin,
            self.assertRaises(LiveError),
        ):
            _read_value(self._write(source="stdin"))
        self.assertEqual(stdin.tell(), 0)

    def test_stdin_keeps_inner_newlines(self) -> None:
        with patch("sys.stdin", io.StringIO("line1\nline2\n")):
            self.assertEqual(_read_value(self._write(source="stdin")), "line1\nline2")

    def test_file_reads_the_declared_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            key = Path(tmp) / "k.pem"
            key.write_text("pem\n", encoding="utf-8")
            write = self._write(source="file", path=str(key))
            self.assertEqual(_read_value(write), "pem")

    def _store(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        (Path(tmp.name) / "e.gpg").write_bytes(b"")
        (Path(tmp.name) / "folder").mkdir()
        env = patch.dict("os.environ", {"PASSWORD_STORE_DIR": tmp.name})
        env.start()
        self.addCleanup(env.stop)

    def test_pass_sends_the_first_line_unless_multiline(self) -> None:
        self._store()
        done = Result([], 0, "line1\nline2\n", "")
        cases = (({}, "line1"), ({"multiline": True}, "line1\nline2"))
        for extra, expected in cases:
            with (
                self.subTest(extra=extra),
                patch("subprocess.run", return_value=done) as run,
            ):
                write = self._write(source="pass", entry="e", **extra)
                self.assertEqual(_read_value(write), expected)
            self.assertEqual(run.call_args.args[0], ["pass", "show", "--", "e"])

    def test_pass_folder_or_missing_entry_is_refused_unread(self) -> None:
        self._store()
        for entry in ("folder", "missing"):
            with (
                self.subTest(entry),
                patch("subprocess.run", side_effect=AssertionError("pass ran")),
                self.assertRaises(LiveError),
            ):
                _read_value(self._write(source="pass", entry=entry))

    def test_an_empty_store_variable_means_the_default_store(self) -> None:
        with tempfile.TemporaryDirectory() as home:
            store = Path(home) / ".password-store"
            store.mkdir()
            (store / "e.gpg").write_bytes(b"")
            with (
                patch.dict("os.environ", {"HOME": home, "PASSWORD_STORE_DIR": ""}),
                patch("subprocess.run", return_value=Result([], 0, "v\n", "")),
            ):
                write = self._write(source="pass", entry="e")
                self.assertEqual(_read_value(write), "v")

    def test_failing_pass_is_a_live_error(self) -> None:
        self._store()
        outcomes = (
            Result([], 1, "", "not in the store"),
            UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid start byte"),
        )
        for outcome in outcomes:
            with (
                self.subTest(outcome=type(outcome).__name__),
                patch("subprocess.run", side_effect=[outcome]),
                self.assertRaises(LiveError),
            ):
                _read_value(self._write(source="pass", entry="e"))

    def test_input_ending_early_is_a_live_error(self) -> None:
        with (
            patch("builtins.input", side_effect=EOFError),
            self.assertRaises(LiveError),
        ):
            _read_value(self._write(source="file"))

    def test_empty_value_is_a_live_error(self) -> None:
        with patch("sys.stdin", io.StringIO("\n")), self.assertRaises(LiveError):
            _read_value(self._write(source="stdin"))


class TestGhSecretSet(unittest.TestCase):
    def test_value_reaches_gh_through_stdin_only(self) -> None:
        fake = FakeGh({}, GITHUB_ORIGIN, writable=True)
        with patch("subprocess.run", fake):
            gh_secret_set("o/r", "updater", "TOKEN", "unique-secret-value")
        self.assertEqual(fake.secrets, [("TOKEN", "updater", "unique-secret-value")])
        self.assertFalse(any("unique-secret-value" in arg for arg in fake.calls[0]))


if __name__ == "__main__":
    unittest.main()
