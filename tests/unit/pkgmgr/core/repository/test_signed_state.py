from __future__ import annotations

import os
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

from pkgmgr.core.git.errors import GitBaseError
from pkgmgr.core.repository.signed_state import (
    SignedState,
    followed_keys,
    newest_signed_state,
)
from tests.support.git_sandbox import git, git_calls, isolated_root
from tests.support.gpg_sandbox import (
    SignedHistory,
    gpg,
    gpg_home,
    make_key,
    make_key_with_subkey,
    needs_gpg,
)

LONG_AGO = ("--faked-system-time", "20200101T000000")


class FollowedKeysTests(unittest.TestCase):
    def test_only_an_entry_with_keys_and_no_commit_is_followed(self) -> None:
        for verified, keys in (
            ({"gpg_keys": ["A", "B"]}, ["A", "B"]),
            ({"gpg_keys": "A"}, ["A"]),
            ({"gpg_keys": ["A"], "commit": "0" * 40}, []),
            ({"commit": "0" * 40}, []),
            ("0" * 40, []),
            ({"gpg_keys": [1234]}, []),
            ({"gpg_keys": []}, []),
            (None, []),
        ):
            with self.subTest(verified=verified):
                self.assertEqual(followed_keys({"verified": verified}), keys)


@needs_gpg
class NewestSignedStateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.keyring = gpg_home(cls.addClassCleanup)
        cls.key, _ = make_key(cls.keyring, "owner")
        cls.foreign, _ = make_key(cls.keyring, "stranger")

    def setUp(self) -> None:
        self.root = isolated_root(self, {"GNUPGHOME": self.keyring})
        self.history = SignedHistory(os.path.join(self.root, "repo"))
        self.base = self.history.commit("base", self.key)

    def _newest(self, key: str = "") -> SignedState | None:
        head = git(self.history.repo, "rev-parse", "HEAD")
        return newest_signed_state(self.history.repo, head, [key or self.key])

    def _use_keyring(self, home: str) -> None:
        environ = patch.dict(os.environ, {"GNUPGHOME": home})
        environ.start()
        self.addCleanup(environ.stop)

    def _write(self, kind: str, raw: str) -> str:
        return subprocess.run(
            ["git", "hash-object", "-t", kind, "-w", "--stdin", "--literally"],
            cwd=self.history.repo,
            input=raw,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()

    def _tag_object(self, name: str, *sign: str) -> str:
        """
        Args:
            name: the name inside the tag, also one that git refuses.
            sign: how gpg signs it.

        Returns:
            The hash of a signed tag object that points at HEAD.
        """
        head = git(self.history.repo, "rev-parse", "HEAD")
        payload = (
            f"object {head}\ntype commit\ntag {name}\n"
            "tagger t <t@example.org> 1577836800 +0000\n\nversion\n"
        )
        signature = gpg(self.keyring, *sign, "--armor", "--detach-sign", stdin=payload)
        return self._write("tag", payload + signature)

    def test_the_newest_signed_state_is_taken(self) -> None:
        signed = self.history.commit("release", self.key)
        self.assertEqual(self._newest(), SignedState(signed, 0))
        self.history.commit("first")
        self.history.merge("second")

        self.assertEqual(self._newest(), SignedState(signed, 2))

    def test_the_search_ends_at_the_first_state_that_counts(self) -> None:
        signed = self.history.commit("release", self.key)
        above = self.history.commit("unsigned")

        with git_calls() as calls:
            self._newest()

        judged = [args[-2] for args, _ in calls if args[0] == "log"]
        self.assertEqual(judged, [above, signed])

    def test_a_signed_tag_on_a_merge_counts(self) -> None:
        merged = self.history.merge("feature")
        self.history.tag("v1.0.0", self.key)
        self.history.commit("later")

        self.assertEqual(self._newest(), SignedState(merged, 1, "v1.0.0"))

    def test_a_renamed_tag_does_not_count(self) -> None:
        self.history.merge("feature")
        tag = self.history.tag("v1.0.0", self.key)
        git(self.history.repo, "tag", "-d", "v1.0.0")
        self.history.point("v2.0.0", tag)

        self.assertEqual(self._newest(), SignedState(self.base, 1))

    def test_a_tag_moved_to_another_commit_does_not_count(self) -> None:
        tag = self.history.tag("v1.0.0", self.key)
        merged = self.history.merge("feature")
        raw = git(self.history.repo, "cat-file", "tag", tag)
        rewritten = self._write("tag", raw.replace(self.base, merged) + "\n")

        for target in (merged, rewritten):
            with self.subTest(target=git(self.history.repo, "cat-file", "-t", target)):
                self.history.point("v1.0.0", target)
                self.assertEqual(self._newest(), SignedState(self.base, 1))

    def test_a_commit_inside_a_branch_does_not_count(self) -> None:
        self.history.merge("feature", self.key)

        self.assertEqual(self._newest(), SignedState(self.base, 1))

    def test_a_merge_cannot_lead_back_to_an_older_version(self) -> None:
        old = self.history.commit("old", self.key)
        self.history.tag("v1.9.0", self.key)
        newest = self.history.commit("new", self.key)
        self.history.tag("v1.10.0", self.key)
        self.history.commit("later")
        git(self.history.repo, "checkout", "-b", "swapped", old)
        git(self.history.repo, "merge", "--no-ff", "-m", "Merge main", "main")

        self.assertEqual(self._newest(), SignedState(newest, 1, "v1.10.0"))

    def _release_apart(self, on_main: str) -> str:
        """
        Args:
            on_main: the key that signs what main gets meanwhile, "" for none.

        Returns:
            The commit of the version v2.0.0, which was finished on a branch of its
            own and then merged into main.
        """
        self.history.tag("v1.0.0", self.key)
        git(self.history.repo, "checkout", "-b", "release")
        git(self.history.repo, "commit", "--allow-empty", "-m", "tested")
        tested = git(self.history.repo, "rev-parse", "HEAD")
        self.history.tag("v2.0.0", self.key)
        git(self.history.repo, "commit", "--allow-empty", "-m", "after the tag")
        self.history.tag("v3.0.0", self.foreign)
        git(self.history.repo, "checkout", "main")
        self.history.commit("meanwhile", on_main)
        git(self.history.repo, "merge", "--no-ff", "-m", "Merge release", "release")
        self.history.commit("later")
        return tested

    def test_a_version_from_a_branch_of_its_own_is_taken(self) -> None:
        tested = self._release_apart("")

        self.assertEqual(self._newest(), SignedState(tested, 3, "v2.0.0"))

    def test_a_version_that_lacks_a_signed_state_of_main_stops(self) -> None:
        self._release_apart(self.key)

        with self.assertRaisesRegex(GitBaseError, "v2.0.0.*lacks commits.*step back"):
            self._newest()

    def test_the_first_signed_version_may_come_from_a_merge(self) -> None:
        history = SignedHistory(os.path.join(self.root, "first"))
        history.commit("unsigned")
        first = history.finish_apart("first", "main", "v1.0.0", self.key)
        history.finish_apart("theirs", "main", "v3.0.0", self.foreign)
        history.finish_apart("second", "main", "v2.0.0", self.key)
        history.join("theirs")
        head = history.join("first")

        found = newest_signed_state(history.repo, head, [self.key])
        self.assertEqual(found, SignedState(first, 2, "v1.0.0"))

        head = history.join("second")
        with self.assertRaisesRegex(GitBaseError, "v2.0.0.*lacks commits of v1.0.0"):
            newest_signed_state(history.repo, head, [self.key])

    def _fix_and_next(self) -> tuple[str, str]:
        """
        Returns:
            The commits of v1.0.1 on the branch `fix` and of v1.1.0 on the branch
            `next`. Both begin at v1.0.0, so neither contains the other.
        """
        self.history.tag("v1.0.0", self.key)
        return (
            self.history.finish_apart("fix", "main", "v1.0.1", self.key),
            self.history.finish_apart("next", "main", "v1.1.0", self.key),
        )

    def test_a_version_that_lacks_one_that_was_merged_before_stops(self) -> None:
        fix, _ = self._fix_and_next()
        self.history.join("fix")
        self.assertEqual(self._newest(), SignedState(fix, 1, "v1.0.1"))
        self.history.join("next")

        with self.assertRaisesRegex(GitBaseError, "v1.1.0.*lacks commits of v1.0.1"):
            self._newest()

        git(self.history.repo, "checkout", "-b", "both")
        both = self.history.finish_apart("healed", "both", "v1.2.0", self.key)
        self.history.join("healed")
        self.assertEqual(self._newest(), SignedState(both, 1, "v1.2.0"))

    def test_a_lower_version_that_is_merged_later_changes_nothing(self) -> None:
        _, newest = self._fix_and_next()
        self.history.join("next")
        self.history.join("fix")

        self.assertEqual(self._newest(), SignedState(newest, 2, "v1.1.0"))

    def test_a_foreign_version_that_was_merged_before_does_not_stop(self) -> None:
        self.history.tag("v1.0.0", self.key)
        self.history.finish_apart("theirs", "main", "v1.0.1", self.foreign)
        newest = self.history.finish_apart("next", "main", "v1.1.0", self.key)
        self.history.join("theirs")
        self.history.join("next")

        self.assertEqual(self._newest(), SignedState(newest, 2, "v1.1.0"))

    def test_a_merged_fix_of_an_older_version_leaves_the_state(self) -> None:
        self.history.commit("old", self.key)
        git(self.history.repo, "branch", "fix")
        newest = self.history.commit("new", self.key)
        self.history.tag("v2.0.0", self.key)
        git(self.history.repo, "checkout", "fix")
        git(self.history.repo, "commit", "--allow-empty", "-m", "fix")
        self.history.tag("v1.0.1", self.key)
        git(self.history.repo, "checkout", "main")
        git(self.history.repo, "merge", "--no-ff", "-m", "Merge fix", "fix")

        self.assertEqual(self._newest(), SignedState(newest, 1, "v2.0.0"))

    def test_only_a_version_of_the_owner_in_this_history_stops(self) -> None:
        self.history.tag("v1.0.0", self.key)
        self.history.merge("feature")
        self.history.tag("v8.0.0", self.foreign, "feature")
        git(self.history.repo, "checkout", "-b", "elsewhere")
        self.history.commit("elsewhere")
        self.history.tag("v9.0.0", self.key)
        git(self.history.repo, "checkout", "main")

        self.assertEqual(self._newest(), SignedState(self.base, 1, "v1.0.0"))

    def test_a_foreign_signature_does_not_count_with_and_without_its_key(self) -> None:
        self.history.commit("foreign", self.foreign)
        self.history.tag("v9.0.0", self.foreign)
        public = gpg(self.keyring, "--armor", "--export", self.key)

        self.assertEqual(self._newest(), SignedState(self.base, 1))
        self.assertEqual(self._newest(self.foreign).version, "v9.0.0")
        only_owner = gpg_home(self.addCleanup)
        gpg(only_owner, "--import", stdin=public)
        self._use_keyring(only_owner)
        self.assertEqual(self._newest(), SignedState(self.base, 1))

    def test_a_tag_whose_name_is_not_exactly_a_version_does_not_count(self) -> None:
        self.history.merge("feature")
        for name in ("1.0.0", "v1.0", "v1.0.0-rc1", "release", "-v1.0.0"):
            self.history.point(name, self._tag_object(name, "-u", self.key))
        steering = self._tag_object("v1.0.0\x1b[2K", "-u", self.key)
        self.history.point("v1.0.0", steering)

        self.assertEqual(self._newest(), SignedState(self.base, 1))

    def test_a_tag_name_that_is_no_utf_8_does_not_hide_the_others(self) -> None:
        self.history.merge("feature")
        self.history.tag("v1.0.0", self.key)
        packed = Path(self.history.repo, ".git", "packed-refs")
        packed.write_bytes(self.base.encode() + b" refs/tags/v\xff\n")

        self.assertEqual(self._newest().version, "v1.0.0")

    def test_the_tag_of_another_tag_does_not_count(self) -> None:
        self.history.merge("feature")
        inner = self.history.tag("v1.0.0", self.foreign)
        git(self.history.repo, "tag", "-u", self.key, "-m", "x", "v1.0.1", inner)

        self.assertEqual(self._newest(), SignedState(self.base, 1))

    def test_a_subkey_counts_for_its_pinned_primary_key(self) -> None:
        primary, subkey = make_key_with_subkey(self.keyring, "traveller")
        merged = self.history.merge("feature")
        self.history.tag("v1.0.0", f"{subkey}!")

        for pinned in (primary, subkey):
            with self.subTest(pinned=pinned):
                self.assertEqual(self._newest(pinned).commit, merged)
        self.assertEqual(self._newest().commit, self.base)

    def test_an_expired_signature_or_key_does_not_count(self) -> None:
        make = (*LONG_AGO, "--passphrase", "", "--quick-gen-key")
        for name, life, sign in (
            ("lasting", "never", ("--default-sig-expire", "1d")),
            ("short", "1d", ()),
        ):
            with self.subTest(name=name):
                gpg(self.keyring, *make, f"{name}@invalid", "ed25519", "sign", life)
                listed = gpg(self.keyring, "--with-colons", "-k", f"{name}@invalid")
                rows = [line.split(":") for line in listed.splitlines()]
                key = next(row[4] for row in rows if row[0] == "pub")
                tag = self._tag_object("v1.0.0", *LONG_AGO, *sign, "-u", key)
                self.history.point("v1.0.0", tag)

                self.assertIsNone(self._newest(key))

    def test_a_revoked_key_does_not_count(self) -> None:
        home = gpg_home(self.addCleanup)
        self._use_keyring(home)
        key, fingerprint = make_key(home, "leaver")
        merged = self.history.merge("feature")
        self.history.tag("v1.0.0", key)
        self.assertEqual(self._newest(key), SignedState(merged, 0, "v1.0.0"))
        revocation = Path(home, "openpgp-revocs.d", f"{fingerprint}.rev")
        text = revocation.read_text(encoding="utf-8")
        gpg(home, "--import", stdin=text.replace(":-----", "-----"))

        self.assertIsNone(self._newest(key))

    def test_a_key_that_pkgmgr_brings_along_counts_for_commits_and_tags(self) -> None:
        public = gpg(self.keyring, "--armor", "--export", self.key)
        self._use_keyring(gpg_home(self.addCleanup))
        shipped = patch(
            "pkgmgr.core.repository.shipped_keys.shipped_key",
            {self.key: public}.get,
        )
        with shipped:
            self.assertEqual(self._newest(), SignedState(self.base, 0))
            self._use_keyring(self.keyring)
            merged = self.history.merge("feature")
            self.history.tag("v1.0.0", self.key)
            self._use_keyring(gpg_home(self.addCleanup))
            self.assertEqual(self._newest(), SignedState(merged, 0, "v1.0.0"))

    def test_a_pinned_key_that_is_nowhere_stops_the_search(self) -> None:
        self.history.merge("feature")
        self.history.tag("v1.0.0", self.key)
        self._use_keyring(gpg_home(self.addCleanup))

        with self.assertRaisesRegex(GitBaseError, f"{self.key}.*gpg --import"):
            self._newest()

    def test_without_gpg_nobody_can_tell(self) -> None:
        self.history.tag("v1.0.0", self.key)
        git(self.history.repo, "config", "gpg.program", "/nonexistent/gpg")

        with self.assertRaisesRegex(GitBaseError, "nonexistent"):
            self._newest()

    def test_nothing_signed_and_no_commit_at_all_give_no_state(self) -> None:
        unsigned = SignedHistory(os.path.join(self.root, "unsigned"))
        head = unsigned.commit("unsigned")

        for commit in (head, ""):
            with self.subTest(commit=commit):
                self.assertIsNone(newest_signed_state(unsigned.repo, commit, ["K"]))


if __name__ == "__main__":
    unittest.main()
