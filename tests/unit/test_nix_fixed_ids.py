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


FIXED_UID, FIXED_GID = subprocess.run(
    ["bash", "-c", 'source "$1"; echo "$NIX_UID $NIX_GID"', "bash", str(USERS_SH)],
    capture_output=True,
    text=True,
    check=True,
).stdout.split()


def _call(function: str, uid: str, gid: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", "-c", STUBBED, "bash", uid, gid, str(USERS_SH), function],
        capture_output=True,
        text=True,
        check=False,
    )


class RequireFixedNixIdsTests(unittest.TestCase):
    def test_the_fixed_ids_pass(self) -> None:
        result = _call("require_fixed_nix_ids", FIXED_UID, FIXED_GID)

        self.assertEqual(result.returncode, 0)

    def test_a_dynamic_uid_fails_the_image_build(self) -> None:
        result = _call("require_fixed_nix_ids", "998", FIXED_GID)

        self.assertEqual(result.returncode, 1)
        self.assertIn("UID 998", result.stderr)

    def test_a_dynamic_gid_fails_the_image_build(self) -> None:
        self.assertEqual(_call("require_fixed_nix_ids", FIXED_UID, "977").returncode, 1)


class AlignNixIdsTests(unittest.TestCase):
    def test_a_preexisting_group_moves_with_its_files(self) -> None:
        calls = _call("align_nix_ids", FIXED_UID, "967").stdout.splitlines()

        self.assertIn(f"groupmod -g {FIXED_GID} nixbld", calls)
        self.assertIn("find / -xdev -gid 967 -exec chgrp -h nixbld {} +", calls)
        self.assertFalse([c for c in calls if c.startswith("usermod")])

    def test_a_preexisting_user_moves_with_its_files(self) -> None:
        calls = _call("align_nix_ids", "998", FIXED_GID).stdout.splitlines()

        self.assertIn(f"usermod -u {FIXED_UID} nix", calls)
        self.assertIn("find / -xdev -uid 998 -exec chown -h nix {} +", calls)
        self.assertFalse([c for c in calls if c.startswith("groupmod")])

    def test_fixed_ids_change_nothing(self) -> None:
        self.assertEqual(_call("align_nix_ids", FIXED_UID, FIXED_GID).stdout, "")


class CreationTests(unittest.TestCase):
    def test_creation_leaves_the_ids_to_the_system(self) -> None:
        script = (
            "getent() { return 2; }; id() { return 1; }; "
            'groupadd() { echo "groupadd $*"; }; useradd() { echo "useradd $*"; }; '
            'source "$1"; ensure_nix_build_group; ensure_nix_user'
        )
        calls = subprocess.run(
            ["bash", "-c", script, "bash", str(USERS_SH)],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.splitlines()

        created = [c for c in calls if c.startswith(("groupadd", "useradd"))]
        self.assertEqual(len(created), 12)
        self.assertFalse([c for c in created if FIXED_UID in c or FIXED_GID in c])


class ForeignBuildGroupTests(unittest.TestCase):
    def test_a_group_with_another_number_stops_with_the_way_out(self) -> None:
        result = _call("refuse_foreign_build_group", FIXED_UID, "995")

        self.assertEqual(result.returncode, 1)
        self.assertIn("995", result.stderr)
        self.assertIn("groupdel nixbld", result.stderr)

    def test_the_group_of_the_nix_installer_passes(self) -> None:
        result = _call("refuse_foreign_build_group", FIXED_UID, FIXED_GID)

        self.assertEqual((result.returncode, result.stderr), (0, ""))


if __name__ == "__main__":
    unittest.main()
