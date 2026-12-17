from __future__ import annotations

import subprocess
import unittest
from pathlib import Path

USERS_SH = Path(__file__).resolve().parents[2] / "scripts" / "nix" / "lib" / "users.sh"


def _require(uid: str, gid: str) -> subprocess.CompletedProcess[str]:
    script = (
        f"id() {{ echo {uid}; }}; "
        f'getent() {{ echo "nixbld:x:{gid}:"; }}; '
        f'source "{USERS_SH}"; require_fixed_nix_ids'
    )
    return subprocess.run(
        ["bash", "-c", script], capture_output=True, text=True, check=False
    )


class RequireFixedNixIdsTests(unittest.TestCase):
    def test_the_fixed_ids_pass(self) -> None:
        self.assertEqual(_require("30000", "30000").returncode, 0)

    def test_a_dynamic_uid_fails_the_image_build(self) -> None:
        result = _require("998", "30000")

        self.assertEqual(result.returncode, 1)
        self.assertIn("UID 998", result.stderr)

    def test_a_dynamic_gid_fails_the_image_build(self) -> None:
        self.assertEqual(_require("30000", "977").returncode, 1)


if __name__ == "__main__":
    unittest.main()
