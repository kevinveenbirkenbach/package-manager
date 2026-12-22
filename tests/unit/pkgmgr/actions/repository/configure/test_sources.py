from __future__ import annotations

import os
import signal
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pkgmgr.actions.repository.configure.declaration import DeclarationError
from pkgmgr.actions.repository.configure.live import LiveError
from pkgmgr.actions.repository.configure.secrets import SecretWrite, check_sources
from pkgmgr.actions.repository.configure.sources import read_allowed, source_policy


def _write(**item: object) -> SecretWrite:
    return SecretWrite(None, {"name": "KEY", **item})


class TestSourcePolicy(unittest.TestCase):
    def _policy(self, **sources: object):
        return source_policy({"repo_configure": {"secret_sources": sources}}, "o/r")

    def test_no_config_allows_no_pass_entry_and_no_file(self) -> None:
        policy = source_policy({}, "o/r")
        for write in (
            _write(source="pass", entry="bots/token"),
            _write(source="file", path="/keys/a.pem"),
        ):
            with self.subTest(write.item), self.assertRaises(DeclarationError):
                check_sources([write], policy)

    def test_prompt_stdin_and_a_typed_file_path_need_no_allow_list(self) -> None:
        check_sources(
            [_write(source="prompt"), _write(source="stdin"), _write(source="file")],
            source_policy({}, "o/r"),
        )

    def test_pass_prefix_matches_whole_segments_only(self) -> None:
        policy = self._policy(**{"pass": ["bots/"]})
        check_sources([_write(source="pass", entry="bots/github/token")], policy)
        for entry in (
            "bots",
            "botsx/token",
            "bots/../mail/password",
            "/bots/token",
            "bots//token",
            "other/token",
        ):
            with self.subTest(entry), self.assertRaises(DeclarationError):
                check_sources([_write(source="pass", entry=entry)], policy)

    def test_file_must_resolve_inside_an_allowed_directory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            keys = Path(tmp).resolve() / "keys"
            keys.mkdir()
            policy = self._policy(files=[f"{keys}/"])
            check_sources([_write(source="file", path=str(keys / "a.pem"))], policy)
            outside = keys.parent / "secret.txt"
            link = keys / "link.pem"
            link.symlink_to(outside)
            for path in (outside, keys / ".." / "secret.txt", link):
                with self.subTest(str(path)), self.assertRaises(DeclarationError):
                    check_sources([_write(source="file", path=str(path))], policy)

    def test_read_refuses_a_file_other_than_the_allowed_one(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            keys = Path(tmp).resolve() / "keys"
            keys.mkdir()
            (keys / "good.pem").write_text("good\n", encoding="utf-8")
            outside = keys.parent / "outside.pem"
            outside.write_text("outside\n", encoding="utf-8")
            link = keys / "link.pem"
            link.symlink_to(keys / "good.pem")
            policy = self._policy(files=[str(keys)])
            check_sources([_write(source="file", path=str(link))], policy)
            self.assertEqual(read_allowed(str(link), policy), "good\n")
            link.unlink()
            link.symlink_to(outside)
            with self.assertRaises(LiveError):
                read_allowed(str(link), policy)

    def test_read_refuses_a_fifo_or_folder_and_closes_it(self) -> None:
        def blocked(_signum: int, _frame: object) -> None:
            raise AssertionError("reading the FIFO blocked")

        previous = signal.signal(signal.SIGALRM, blocked)
        self.addCleanup(signal.signal, signal.SIGALRM, previous)
        self.addCleanup(signal.alarm, 0)
        signal.alarm(5)
        with tempfile.TemporaryDirectory() as tmp:
            keys = Path(tmp).resolve()
            os.mkfifo(keys / "pipe.pem")
            (keys / "folder.pem").mkdir()
            policy = self._policy(files=[str(keys)])
            for name in ("pipe.pem", "folder.pem"):
                open_fds = len(os.listdir("/proc/self/fd"))
                with self.subTest(name), self.assertRaises(LiveError):
                    read_allowed(str(keys / name), policy)
                self.assertEqual(len(os.listdir("/proc/self/fd")), open_fds)

    def test_every_refused_secret_is_named(self) -> None:
        writes = [
            SecretWrite(None, {"name": "A", "source": "pass", "entry": "x"}),
            SecretWrite("prod", {"name": "B", "source": "file", "path": "/etc/y"}),
        ]
        with self.assertRaises(DeclarationError) as caught:
            check_sources(writes, source_policy({}, "o/r"))
        self.assertIn(str(writes[0]), str(caught.exception))
        self.assertIn(str(writes[1]), str(caught.exception))

    def test_repository_scope_adds_to_the_global_list_for_its_slug_only(self) -> None:
        policy = self._policy(
            **{"pass": ["shared/"], "O/R": {"id": 7, "pass": ["bots/"]}}
        )
        check_sources(
            [
                _write(source="pass", entry="shared/token"),
                _write(source="pass", entry="bots/token"),
            ],
            policy,
        )
        self.assertEqual(policy.repository_id, 7)
        other = source_policy(
            {"repo_configure": {"secret_sources": {"o/r": {"id": 7, "pass": ["b/"]}}}},
            "x/y",
        )
        self.assertIsNone(other.repository_id)
        with self.assertRaises(DeclarationError):
            check_sources([_write(source="pass", entry="b/token")], other)

    def test_empty_section_allows_nothing(self) -> None:
        policy = source_policy({"repo_configure": None}, "o/r")
        with self.assertRaises(DeclarationError):
            check_sources([_write(source="pass", entry="bots/token")], policy)

    def test_malformed_allow_list_is_refused(self) -> None:
        for config in (
            {"repo_configure": []},
            {"repo_configure": {"secret_sources": {"pass": {"bots": True}}}},
            {"repo_configure": {"secret_sources": {"pass": ["/"]}}},
            {"repo_configure": {"secret_sources": {"files": [""]}}},
            {"repo_configure": {"secret_sources": {"env": ["X"]}}},
            {"repo_configure": {"secret_sources": {"a/b": ["bots/"]}}},
            {"repo_configure": {"secret_sources": {"a/b": {"id": 1, "env": ["X"]}}}},
            {"repo_configure": {"secret_sources": {"a/b": {"id": 1, "pass": ["/"]}}}},
            {"repo_configure": {"secret_sources": {123: ["bots/"]}}},
            {"repo_configure": {"secret_sources": {"a/b": {"id": 1, 1: []}}}},
            {"repo_configure": {"secret_sources": {"o/r/": {"id": 1}}}},
            {"repo_configure": {"secret_sources": {"/r": {"id": 1}}}},
            {"repo_configure": {"secret_sources": {"o/r/x": {"id": 1}}}},
            {"repo_configure": {"secret_sources": {"a/b": {"pass": ["b/"]}}}},
            {"repo_configure": {"secret_sources": {"a/b": {"id": True}}}},
            {"repo_configure": {"secret_sources": {"a/b": {"id": "1"}}}},
            {"repo_configure": {"secret_sources": {"a/b": {"id": 0}}}},
            {
                "repo_configure": {
                    "secret_sources": {"o/r": {"id": 1}, "O/R": {"id": 2}}
                }
            },
        ):
            with self.subTest(config), self.assertRaises(DeclarationError):
                source_policy(config, "o/r")

    def test_files_directory_that_cannot_be_resolved_is_refused(self) -> None:
        loop = RuntimeError("Symlink loop")
        for sources in ({"files": ["/keys"]}, {"a/b": {"id": 1, "files": ["/keys"]}}):
            resolve = patch.object(Path, "resolve", side_effect=loop)
            with self.subTest(sources), resolve, self.assertRaises(DeclarationError):
                self._policy(**sources)

    def test_path_with_a_null_byte_is_refused_not_raised(self) -> None:
        for sources in ({"files": ["/keys\0"]}, {"a/b": {"id": 1, "files": ["/k\0"]}}):
            with self.subTest(sources), self.assertRaises(DeclarationError):
                self._policy(**sources)
        policy = self._policy(files=["/keys"])
        with self.assertRaises(DeclarationError):
            check_sources([_write(source="file", path="/keys/a\0.pem")], policy)


if __name__ == "__main__":
    unittest.main()
