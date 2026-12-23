from __future__ import annotations

import hashlib
import os
import stat
import tempfile
import unittest
from pathlib import Path

import yaml

from pkgmgr.core.credentials.rotation import (
    RotateOptions,
    Rotation,
    RotationError,
    StateStore,
)
from pkgmgr.core.credentials.rotation.handlers.provider_token import (
    BOTFATHER_URL,
    ROBOT_WEBSERVICE_URL,
    TELEGRAM_API,
)
from pkgmgr.core.credentials.rotation.inventory import read_value, write_value

from .fakes import FakeIO, assert_never_leaked

INVENTORY = (
    "# group vars\n"
    "TELEGRAM_CHAT_ID: 4711\n"
    'TELEGRAM_BOT_TOKEN: "111:OLDTOKEN"  # bot\n'
    "HETZNER_ROBOT_USER: '#ws+olduser'\n"
    "HETZNER_ROBOT_PASSWORD: oldpassword\n"
    "nested:\n"
    "  TELEGRAM_BOT_TOKEN: untouched\n"
)
NEW_TOKEN = "222:NEWTOKENVALUE"
NEW_PASSWORD = "new pass'word"


class ProviderTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.inventory = self.tmp / "all.yml"
        self.inventory.write_text(INVENTORY, encoding="utf-8")
        self.inventory.chmod(0o640)
        self.state_path = self.tmp / "credentials.json"
        self.store = StateStore(self.state_path)

    def tearDown(self) -> None:
        self._tmp.cleanup()


class TestInventoryEdit(ProviderTestCase):
    def test_reads_plain_single_and_double_quoted_values(self) -> None:
        self.assertEqual(
            read_value(self.inventory, "TELEGRAM_BOT_TOKEN"), "111:OLDTOKEN"
        )
        self.assertEqual(
            read_value(self.inventory, "HETZNER_ROBOT_USER"), "#ws+olduser"
        )
        self.assertEqual(
            read_value(self.inventory, "HETZNER_ROBOT_PASSWORD"), "oldpassword"
        )

    def test_write_changes_only_the_value_and_keeps_quotes_comment_and_mode(
        self,
    ) -> None:
        write_value(self.inventory, "TELEGRAM_BOT_TOKEN", NEW_TOKEN)
        write_value(self.inventory, "HETZNER_ROBOT_PASSWORD", NEW_PASSWORD)
        expected = INVENTORY.replace('"111:OLDTOKEN"', f'"{NEW_TOKEN}"').replace(
            "HETZNER_ROBOT_PASSWORD: oldpassword",
            'HETZNER_ROBOT_PASSWORD: "new pass\'word"',
        )
        self.assertEqual(self.inventory.read_text(encoding="utf-8"), expected)
        self.assertEqual(stat.S_IMODE(self.inventory.stat().st_mode), 0o640)
        self.assertEqual(
            read_value(self.inventory, "HETZNER_ROBOT_PASSWORD"), NEW_PASSWORD
        )

    def test_write_through_a_symlink_changes_the_file_behind_it(self) -> None:
        link = self.tmp / "link.yml"
        link.symlink_to(self.inventory)
        write_value(link, "TELEGRAM_BOT_TOKEN", NEW_TOKEN)
        self.assertTrue(link.is_symlink())
        self.assertEqual(read_value(self.inventory, "TELEGRAM_BOT_TOKEN"), NEW_TOKEN)
        self.assertEqual(stat.S_IMODE(self.inventory.stat().st_mode), 0o640)

    def test_write_keeps_crlf_line_ends(self) -> None:
        crlf = INVENTORY.replace("\n", "\r\n")
        self.inventory.write_bytes(crlf.encode("utf-8"))
        write_value(self.inventory, "HETZNER_ROBOT_PASSWORD", "changed")
        self.assertEqual(
            self.inventory.read_bytes(),
            crlf.replace("oldpassword", "changed").encode("utf-8"),
        )

    def test_hash_inside_a_plain_value_is_read_and_replaced_like_yaml(self) -> None:
        self.inventory.write_text(
            "HETZNER_ROBOT_PASSWORD: old#pw\nHETZNER_ROBOT_USER: a b  # user\nTELEGRAM_BOT_TOKEN: #none\n",
            encoding="utf-8",
        )
        loaded = yaml.safe_load(self.inventory.read_text(encoding="utf-8"))
        for key in ("HETZNER_ROBOT_PASSWORD", "HETZNER_ROBOT_USER"):
            self.assertEqual(read_value(self.inventory, key), loaded[key])
        write_value(self.inventory, "HETZNER_ROBOT_PASSWORD", "N123")
        write_value(self.inventory, "TELEGRAM_BOT_TOKEN", "1:T")
        loaded = yaml.safe_load(self.inventory.read_text(encoding="utf-8"))
        self.assertEqual(loaded["HETZNER_ROBOT_PASSWORD"], "N123")
        self.assertEqual(loaded["TELEGRAM_BOT_TOKEN"], "1:T")
        self.assertEqual(read_value(self.inventory, "HETZNER_ROBOT_PASSWORD"), "N123")
        self.assertIn(
            "HETZNER_ROBOT_USER: a b  # user\n",
            self.inventory.read_text(encoding="utf-8"),
        )

    def test_missing_duplicate_or_vaulted_key_is_refused(self) -> None:
        self.inventory.write_text(
            "A: 1\nA: 2\nV: !vault |\n  $ANSIBLE_VAULT;1.1;AES256\n", encoding="utf-8"
        )
        for key in ("A", "V", "MISSING"):
            with self.assertRaises(RotationError):
                read_value(self.inventory, key)


class TestProviderTokenHandler(ProviderTestCase):
    def test_telegram_token_is_written_in_place_and_checked_with_get_me(self) -> None:
        io = FakeIO(secrets=[NEW_TOKEN])
        rotation = Rotation(io, self.store)
        options = RotateOptions(inventory_file=str(self.inventory))
        self.assertEqual(
            rotation.start("provider-token", "TELEGRAM_BOT_TOKEN", options), 0
        )
        self.assertEqual(read_value(self.inventory, "TELEGRAM_BOT_TOKEN"), NEW_TOKEN)
        self.assertIn(
            "  TELEGRAM_BOT_TOKEN: untouched\n",
            self.inventory.read_text(encoding="utf-8"),
        )
        self.assertEqual(io.opened, [BOTFATHER_URL])
        self.assertEqual(io.http, [(f"{TELEGRAM_API}/bot{NEW_TOKEN}/getMe", None)])
        self.assertEqual(
            self.store.get("provider-token:TELEGRAM_BOT_TOKEN")["refs"]["key"],
            "TELEGRAM_BOT_TOKEN",
        )
        self.assertEqual(
            rotation.complete(
                "provider-token", "TELEGRAM_BOT_TOKEN", RotateOptions(force=True)
            ),
            0,
        )
        assert_never_leaked(self, io, NEW_TOKEN, self.state_path)
        assert_never_leaked(self, io, "OLDTOKEN", self.state_path)

    def _start_hetzner_password(self) -> FakeIO:
        io = FakeIO(secrets=[NEW_PASSWORD], http_code=404)
        options = RotateOptions(inventory_file=str(self.inventory))
        self.assertEqual(
            Rotation(io, self.store).start(
                "provider-token", "HETZNER_ROBOT_PASSWORD", options
            ),
            0,
        )
        return io

    def test_hetzner_password_verifies_with_basic_auth_from_the_file(self) -> None:
        io = self._start_hetzner_password()
        self.assertEqual(
            io.http, [(ROBOT_WEBSERVICE_URL, ("#ws+olduser", NEW_PASSWORD))]
        )
        assert_never_leaked(self, io, NEW_PASSWORD, self.state_path)

    def test_operator_chosen_password_leaves_no_bare_sha256_prefix(self) -> None:
        io = self._start_hetzner_password()
        for value in (NEW_PASSWORD, "oldpassword"):
            bare = hashlib.sha256(value.encode("utf-8")).hexdigest()[:12]
            assert_never_leaked(self, io, bare, self.state_path)

    def test_rejected_value_fails_and_unreadable_key_stops_before_the_provider(
        self,
    ) -> None:
        io = FakeIO(secrets=[NEW_TOKEN], http_code=401)
        options = RotateOptions(inventory_file=str(self.inventory))
        self.assertEqual(
            Rotation(io, self.store).start(
                "provider-token", "TELEGRAM_BOT_TOKEN", options
            ),
            1,
        )
        io = FakeIO(secrets=[NEW_TOKEN])
        other = RotateOptions(
            inventory_file=str(self.inventory), key="NO_SUCH_KEY", force=True
        )
        self.assertEqual(
            Rotation(io, self.store).start(
                "provider-token", "TELEGRAM_BOT_TOKEN", other
            ),
            1,
        )
        self.assertEqual((io.opened, io.secrets), ([], [NEW_TOKEN]))

    @unittest.skipIf(os.geteuid() == 0, "root writes into a read-only directory")
    def test_a_read_only_directory_stops_before_the_provider(self) -> None:
        folder = self.tmp / "read-only"
        folder.mkdir()
        inventory = folder / "all.yml"
        inventory.write_text(INVENTORY, encoding="utf-8")
        folder.chmod(0o500)
        io = FakeIO(secrets=[NEW_TOKEN])
        options = RotateOptions(inventory_file=str(inventory))

        code = Rotation(io, self.store).start(
            "provider-token", "TELEGRAM_BOT_TOKEN", options
        )

        self.assertEqual((code, io.opened, io.secrets), (1, [], [NEW_TOKEN]))
        with self.assertRaises(RotationError):
            write_value(inventory, "TELEGRAM_BOT_TOKEN", NEW_TOKEN)
        self.assertEqual(inventory.read_text(encoding="utf-8"), INVENTORY)

    def test_needs_an_inventory_file(self) -> None:
        io = FakeIO(secrets=[NEW_TOKEN])
        self.assertEqual(
            Rotation(io, self.store).start(
                "provider-token", "TELEGRAM_BOT_TOKEN", RotateOptions()
            ),
            1,
        )


if __name__ == "__main__":
    unittest.main()
