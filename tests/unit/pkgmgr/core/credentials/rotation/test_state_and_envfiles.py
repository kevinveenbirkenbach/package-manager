from __future__ import annotations

import hashlib
import os
import stat
import tempfile
from pathlib import Path
from unittest import TestCase, main, mock

from pkgmgr.core.credentials.rotation import envfiles
from pkgmgr.core.credentials.rotation.state import (
    DIGEST_KEY_BYTES,
    DIGEST_KEY_NAME,
    StateStore,
    default_state_path,
    digest,
)

from .fakes import DIGEST_KEY

OLD_GHO = "gho_" + "o" * 36
NEW_GHO = "gho_" + "n" * 36
OTHER_GHO = "gho_" + "x" * 36


def is_old(*olds: str):
    return lambda value: value in olds


class TempRootCase(TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()


class TestState(TempRootCase):
    def test_digest_is_keyed_and_no_bare_sha256_prefix(self) -> None:
        bare = hashlib.sha256(b"hunter2").hexdigest()[:12]
        self.assertRegex(digest("hunter2", DIGEST_KEY), r"^hmac-sha256:[0-9a-f]{12}$")
        self.assertNotIn(bare, digest("hunter2", DIGEST_KEY))
        self.assertNotEqual(digest("hunter2", DIGEST_KEY), digest("hunter2", b"o" * 32))
        self.assertNotEqual(digest("a", DIGEST_KEY), digest("b", DIGEST_KEY))

    def test_digest_key_is_random_private_and_stable(self) -> None:
        store = StateStore(self.root / "pkgmgr" / "credentials.json")
        key = store.digest_key()
        self.assertEqual(len(key), DIGEST_KEY_BYTES)
        self.assertEqual(store.digest_key(), key)
        path = self.root / "pkgmgr" / DIGEST_KEY_NAME
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertNotEqual(
            StateStore(self.root / "other" / "credentials.json").digest_key(), key
        )

    def test_state_path_follows_xdg_state_home(self) -> None:
        with mock.patch.dict(os.environ, {"XDG_STATE_HOME": str(self.root)}):
            self.assertEqual(
                default_state_path(), self.root / "pkgmgr" / "credentials.json"
            )

    def test_store_round_trips_with_private_modes(self) -> None:
        path = self.root / "state" / "pkgmgr" / "credentials.json"
        store = StateStore(path)
        self.assertEqual(store.get("pypi"), {})
        store.put("pypi", {"pending": True})
        store.put("ssh", {"pending": False})
        self.assertEqual(store.get("pypi"), {"pending": True})
        self.assertEqual(set(store.load()), {"pypi", "ssh"})
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(path.parent.stat().st_mode), 0o700)

    def test_a_state_the_disk_does_not_take_leaves_the_old_one_whole(self) -> None:
        store = StateStore(self.root / "credentials.json")
        store.put("pypi", {"pending": True})

        with (
            mock.patch("os.fsync", side_effect=OSError("disk full")),
            self.assertRaisesRegex(OSError, "disk full"),
        ):
            store.put("ssh", {"pending": False})

        self.assertEqual(store.load(), {"pypi": {"pending": True}})
        self.assertEqual(os.listdir(self.root), ["credentials.json"])

    def test_a_state_others_can_read_becomes_private_again(self) -> None:
        path = self.root / "credentials.json"
        store = StateStore(path)
        store.put("pypi", {"pending": True})
        path.chmod(0o644)

        store.put("ssh", {"pending": False})

        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)

    def test_a_link_in_place_of_the_state_goes_and_its_target_keeps_its_rights(
        self,
    ) -> None:
        target = self.root / "target.json"
        target.write_text("{}", encoding="utf-8")
        target.chmod(0o644)
        path = self.root / "credentials.json"
        path.symlink_to(target)

        StateStore(path).put("ssh", {"pending": False})

        self.assertFalse(path.is_symlink())
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o644)


class TestEnvFiles(TempRootCase):
    def _write(self, relative: str, text: str) -> Path:
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def test_finds_only_env_and_custom_env_outside_git(self) -> None:
        self._write("a/.env", "X=1\n")
        self._write("b/custom.env", "X=1\n")
        self._write("c/other.env", "X=1\n")
        self._write(".git/.env", "X=1\n")
        found = [
            path.relative_to(self.root).as_posix()
            for path in envfiles.find_env_files(self.root)
        ]
        self.assertEqual(found, ["a/.env", "b/custom.env"])

    def test_a_linked_env_file_is_rewritten_where_it_leads(self) -> None:
        keys = self._write("elsewhere/keys", f"A={OLD_GHO}\n")
        link = self._write("w4/README", "").with_name(".env")
        link.symlink_to(keys)
        link.with_name("custom.env").symlink_to(self.root / "gone")
        matcher = envfiles.GhoTokenMatcher()

        counts = envfiles.sweep(self.root, matcher, NEW_GHO, is_old(OLD_GHO))
        envfiles.replace_values(counts, matcher, NEW_GHO, is_old(OLD_GHO))

        self.assertEqual([(c.path, c.stale) for c in counts], [(keys, 1)])
        self.assertEqual(keys.read_text(encoding="utf-8"), f"A={NEW_GHO}\n")
        self.assertTrue(link.is_symlink())

    def test_gho_sweep_counts_and_rewrites_only_stale_lines(self) -> None:
        stale = self._write(
            "w1/.env", f'NIX_CONFIG="access-tokens = github.com={OLD_GHO}"\nA=1\n'
        )
        self._write("w2/custom.env", f"NIX_GITHUB_TOKEN={NEW_GHO}\n")
        os.chmod(stale, 0o640)
        matcher = envfiles.GhoTokenMatcher()
        counts = envfiles.sweep(self.root, matcher, NEW_GHO, is_old(OLD_GHO))
        self.assertEqual([(c.stale, c.current) for c in counts], [(1, 0), (0, 1)])
        self.assertEqual(
            envfiles.replace_values(counts, matcher, NEW_GHO, is_old(OLD_GHO)), 1
        )
        text = stale.read_text(encoding="utf-8")
        self.assertIn(NEW_GHO, text)
        self.assertNotIn(OLD_GHO, text)
        self.assertTrue(text.endswith("A=1\n"))
        self.assertEqual(stat.S_IMODE(stale.stat().st_mode), 0o640)
        swept = envfiles.sweep(self.root, matcher, NEW_GHO, is_old(OLD_GHO))
        self.assertEqual(sum(c.stale for c in swept), 0)

    def test_gho_token_of_another_account_is_unrelated_and_left_alone(self) -> None:
        line = f"A={OLD_GHO}\nB={OTHER_GHO}\n"
        other = self._write("w3/.env", line)
        matcher = envfiles.GhoTokenMatcher()
        counts = envfiles.sweep(self.root, matcher, NEW_GHO, is_old(OLD_GHO))
        self.assertEqual(
            [(c.stale, c.current, c.unrelated) for c in counts], [(1, 0, 1)]
        )
        envfiles.replace_values(counts, matcher, NEW_GHO, is_old(OLD_GHO))
        self.assertEqual(
            other.read_text(encoding="utf-8"), f"A={NEW_GHO}\nB={OTHER_GHO}\n"
        )

    def test_key_matcher_keeps_quotes_and_export(self) -> None:
        path = self._write(
            ".env",
            "export API_OPENAI_KEY='old-one'\nINFINITO_API_OPENAI_KEY=\"old-two\"\n"
            "API_OPENAI_KEY_FILE=keep\nOTHER=old-one\nAPI_OPENAI_KEY=\n",
        )
        matcher = envfiles.KeyMatcher(("API_OPENAI_KEY", "INFINITO_API_OPENAI_KEY"))
        old = is_old("old-one", "old-two")
        counts = envfiles.sweep(self.root, matcher, "fresh", old)
        self.assertEqual((counts[0].stale, counts[0].current), (2, 0))
        envfiles.replace_values(counts, matcher, "fresh", old)
        self.assertEqual(
            path.read_text(encoding="utf-8"),
            "export API_OPENAI_KEY='fresh'\nINFINITO_API_OPENAI_KEY=\"fresh\"\n"
            "API_OPENAI_KEY_FILE=keep\nOTHER=old-one\nAPI_OPENAI_KEY=\n",
        )

    def test_key_matcher_strips_inline_comments_and_keeps_them_on_rewrite(self) -> None:
        path = self._write(
            ".env",
            "API_OPENAI_KEY=fresh # prod\n"
            'INFINITO_API_OPENAI_KEY="old" # ci\n'
            "API_OPENAI_KEY=project-key\n"
            "API_OPENAI_KEY=a#b\n",
        )
        matcher = envfiles.KeyMatcher(("API_OPENAI_KEY", "INFINITO_API_OPENAI_KEY"))
        self.assertEqual(matcher.values("API_OPENAI_KEY=a#b\n"), ["a#b"])
        self.assertEqual(matcher.values("API_OPENAI_KEY= # none\n"), [])
        counts = envfiles.sweep(self.root, matcher, "fresh", is_old("old"))
        self.assertEqual(
            (counts[0].stale, counts[0].current, counts[0].unrelated), (1, 1, 2)
        )
        envfiles.replace_values(counts, matcher, "fresh", is_old("old"))
        self.assertEqual(
            path.read_text(encoding="utf-8"),
            "API_OPENAI_KEY=fresh # prod\n"
            'INFINITO_API_OPENAI_KEY="fresh" # ci\n'
            "API_OPENAI_KEY=project-key\n"
            "API_OPENAI_KEY=a#b\n",
        )

    def test_rewrite_keeps_crlf_line_ends(self) -> None:
        path = self.root / ".env"
        path.write_bytes(b"A=1\r\nAPI_OPENAI_KEY=old # ci\r\n")
        matcher = envfiles.KeyMatcher(("API_OPENAI_KEY",))
        counts = envfiles.sweep(self.root, matcher, "fresh", is_old("old"))
        envfiles.replace_values(counts, matcher, "fresh", is_old("old"))
        self.assertEqual(path.read_bytes(), b"A=1\r\nAPI_OPENAI_KEY=fresh # ci\r\n")

    def test_a_file_that_turned_unreadable_before_the_rewrite_is_kept(self) -> None:
        path = self._write(".env", "API_OPENAI_KEY=old\n")
        matcher = envfiles.KeyMatcher(("API_OPENAI_KEY",))
        counts = envfiles.sweep(self.root, matcher, "fresh", is_old("old"))
        path.write_bytes(b"API_OPENAI_KEY=old\xff\n")
        rewritten = envfiles.replace_values(counts, matcher, "fresh", is_old("old"))
        self.assertEqual(rewritten, 0)
        self.assertEqual(path.read_bytes(), b"API_OPENAI_KEY=old\xff\n")


if __name__ == "__main__":
    main()
