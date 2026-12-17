from __future__ import annotations

import subprocess
import unittest
from pathlib import Path

USERS_SH = Path(__file__).resolve().parents[2] / "scripts" / "nix" / "lib" / "users.sh"

STUBBED = (
    'stub_uid="$1"; stub_gid="$2"; '
    'id() { echo "$stub_uid"; }; '
    'getent() { echo "nixbld:x:$stub_gid:"; }; '
    'groupmod() { echo "groupmod $*"; }; '
    'usermod() { echo "usermod $*"; }; '
    'find() { echo "find $*"; }; '
    'source "$3"; "$4"'
)


def _call(function: str, uid: str, gid: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", "-c", STUBBED, "bash", uid, gid, str(USERS_SH), function],
        capture_output=True,
        text=True,
        check=False,
    )


class RequireFixedNixIdsTests(unittest.TestCase):
    def test_the_fixed_ids_pass(self) -> None:
        self.assertEqual(_call("require_fixed_nix_ids", "30000", "30000").returncode, 0)

    def test_a_dynamic_uid_fails_the_image_build(self) -> None:
        result = _call("require_fixed_nix_ids", "998", "30000")

        self.assertEqual(result.returncode, 1)
        self.assertIn("UID 998", result.stderr)

    def test_a_dynamic_gid_fails_the_image_build(self) -> None:
        self.assertEqual(_call("require_fixed_nix_ids", "30000", "977").returncode, 1)


class AlignNixIdsTests(unittest.TestCase):
    def test_a_preexisting_group_moves_with_its_files(self) -> None:
        calls = _call("align_nix_ids", "30000", "967").stdout.splitlines()

        self.assertIn("groupmod -g 30000 nixbld", calls)
        self.assertIn("find / -xdev -gid 967 -exec chgrp -h nixbld {} +", calls)
        self.assertFalse([c for c in calls if c.startswith("usermod")])

    def test_a_preexisting_user_moves_with_its_files(self) -> None:
        calls = _call("align_nix_ids", "998", "30000").stdout.splitlines()

        self.assertIn("usermod -u 30000 nix", calls)
        self.assertIn("find / -xdev -uid 998 -exec chown -h nix {} +", calls)
        self.assertFalse([c for c in calls if c.startswith("groupmod")])

    def test_fixed_ids_change_nothing(self) -> None:
        self.assertEqual(_call("align_nix_ids", "30000", "30000").stdout, "")


if __name__ == "__main__":
    unittest.main()
