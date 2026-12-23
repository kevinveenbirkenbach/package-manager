from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def _pinned_image(distro: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            "bash",
            "-c",
            'source "$1"; pinned_image "$2"',
            "bash",
            "scripts/build/base.sh",
            distro,
        ],
        check=False,
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
    )


def _build_image(*args: str, **env: str):
    with tempfile.TemporaryDirectory() as tmp:
        log = Path(tmp) / "docker.log"
        log.touch()
        docker = Path(tmp) / "docker"
        docker.write_text(f'#!/usr/bin/env bash\necho "$*" >> "{log}"\n')
        docker.chmod(0o755)
        inherited = {k: v for k, v in os.environ.items() if k != "BASE_IMAGE"}
        path = f"{tmp}{os.pathsep}{inherited['PATH']}"
        result = subprocess.run(
            ["bash", "scripts/build/image.sh", *args],
            check=False,
            cwd=REPO_ROOT,
            env={**inherited, "PATH": path, **env},
            capture_output=True,
            text=True,
        )
        return result, log.read_text().splitlines()


class PinnedImageTests(unittest.TestCase):
    def test_every_distro_is_pinned_by_digest(self) -> None:
        installers = list((REPO_ROOT / "scripts/installation").glob("*/package.sh"))
        self.assertTrue(installers)
        for distro in (installer.parent.name for installer in installers):
            with self.subTest(distro=distro):
                result = _pinned_image(distro)

                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertRegex(
                    result.stdout,
                    rf"^\S*\b{distro}\b\S*@sha256:[0-9a-f]{{64}}\n$",
                )

    def test_a_distro_the_dockerfile_does_not_pin_is_refused(self) -> None:
        for distro in ("manjaro", "none", ""):
            with self.subTest(distro=distro):
                result = _pinned_image(distro)

                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout, "")
                self.assertIn(f"Unknown distro '{distro}'", result.stderr)


class LocalBuildTests(unittest.TestCase):
    def test_a_build_starts_from_the_pinned_stage(self) -> None:
        pinned = _pinned_image("debian").stdout
        for env in ({}, {"BASE_IMAGE": ""}):
            with self.subTest(env=str(env)):
                result, calls = _build_image(PKGMGR_DISTRO="debian", **env)

                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(
                    calls, ["build --build-arg PKGMGR_DISTRO=debian -t pkgmgr-debian ."]
                )
                self.assertIn(f"BASE_IMAGE = {pinned}", result.stdout)

    def test_base_image_replaces_the_pinned_stage(self) -> None:
        result, calls = _build_image(
            PKGMGR_DISTRO="debian",
            BASE_IMAGE="local/base",
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            calls,
            [
                (
                    "build --build-arg PKGMGR_DISTRO=debian "
                    "--build-context debian=docker-image://local/base "
                    "-t pkgmgr-debian ."
                )
            ],
        )
        self.assertIn("BASE_IMAGE = local/base\n", result.stdout)

    def test_base_image_is_refused_for_a_pushed_image(self) -> None:
        result, calls = _build_image(
            "--push",
            "--tag",
            "ghcr.io/o/image:tag",
            PKGMGR_DISTRO="debian",
            BASE_IMAGE="local/base",
        )

        self.assertEqual(result.returncode, 2)
        self.assertIn("BASE_IMAGE is only supported for local builds", result.stderr)
        self.assertEqual(calls, [])

    def test_an_unknown_distro_never_reaches_docker(self) -> None:
        result, calls = _build_image(PKGMGR_DISTRO="manjaro")

        self.assertEqual(result.returncode, 1)
        self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main()
