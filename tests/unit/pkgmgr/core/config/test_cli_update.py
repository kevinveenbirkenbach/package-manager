from __future__ import annotations

import io
import os
import sys
import tempfile
import threading
import types
import unittest
from pathlib import Path
from unittest.mock import patch

import yaml

from pkgmgr.cli.commands import config as config_cmd
from pkgmgr.core.config.save import save_user_config, user_config_lock


class FindDefaultsSourceDirTests(unittest.TestCase):
    def test_prefers_pkg_root_config_over_project_root_config(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            pkg_root = root / "site-packages" / "pkgmgr"
            pkg_root.mkdir(parents=True)

            # both exist
            (pkg_root / "config").mkdir(parents=True)
            (pkg_root.parent / "config").mkdir(parents=True)

            fake_pkgmgr = types.SimpleNamespace(__file__=str(pkg_root / "__init__.py"))
            with patch.dict(sys.modules, {"pkgmgr": fake_pkgmgr}):
                found = config_cmd._find_defaults_source_dir()

            self.assertEqual(Path(found).resolve(), (pkg_root / "config").resolve())

    def test_a_config_dir_beside_the_package_is_not_taken(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            pkg_root = root / "site-packages" / "pkgmgr"
            pkg_root.mkdir(parents=True)

            (pkg_root.parent / "config").mkdir(parents=True)

            fake_pkgmgr = types.SimpleNamespace(__file__=str(pkg_root / "__init__.py"))
            with patch.dict(sys.modules, {"pkgmgr": fake_pkgmgr}):
                found = config_cmd._find_defaults_source_dir()

            self.assertIsNone(found)

    def test_returns_none_when_no_config_dirs_exist(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            pkg_root = root / "site-packages" / "pkgmgr"
            pkg_root.mkdir(parents=True)

            fake_pkgmgr = types.SimpleNamespace(__file__=str(pkg_root / "__init__.py"))
            with patch.dict(sys.modules, {"pkgmgr": fake_pkgmgr}):
                found = config_cmd._find_defaults_source_dir()

            self.assertIsNone(found)


class UpdateDefaultConfigsTests(unittest.TestCase):
    def test_copies_yaml_files_skips_config_yaml(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            source_dir = root / "src"
            source_dir.mkdir()

            # Create files
            (source_dir / "a.yaml").write_text("x: 1\n", encoding="utf-8")
            (source_dir / "b.yml").write_text("y: 2\n", encoding="utf-8")
            (source_dir / "config.yaml").write_text(
                "should_not_copy: true\n", encoding="utf-8"
            )
            (source_dir / "notes.txt").write_text("nope\n", encoding="utf-8")

            home = root / "home"
            dest_cfg_dir = home / ".config" / "pkgmgr"
            dest_cfg_dir.mkdir(parents=True)
            user_config_path = str(dest_cfg_dir / "config.yaml")

            # Patch the source dir finder to our temp source_dir
            with (
                patch.object(
                    config_cmd,
                    "_find_defaults_source_dir",
                    return_value=str(source_dir),
                ),
                patch.dict(os.environ, {"HOME": str(home)}),
            ):
                config_cmd._update_default_configs(user_config_path)

            self.assertTrue((dest_cfg_dir / "a.yaml").is_file())
            self.assertTrue((dest_cfg_dir / "b.yml").is_file())
            self.assertFalse(
                (dest_cfg_dir / "config.yaml").exists(),
                "the source config.yaml must not be copied over the user's own",
            )

            # Ensure config.yaml was not overwritten (it may exist, but should remain original if we create it)
            # We'll strengthen: create an original config.yaml then re-run
            (dest_cfg_dir / "config.yaml").write_text(
                "original: true\n", encoding="utf-8"
            )

            with (
                patch.object(
                    config_cmd,
                    "_find_defaults_source_dir",
                    return_value=str(source_dir),
                ),
                patch.dict(os.environ, {"HOME": str(home)}),
            ):
                config_cmd._update_default_configs(user_config_path)

            self.assertEqual(
                (dest_cfg_dir / "config.yaml").read_text(encoding="utf-8"),
                "original: true\n",
            )

    def _update_from(self, source_dir: Path, dest_dir: Path) -> None:
        with (
            patch.object(
                config_cmd, "_find_defaults_source_dir", return_value=str(source_dir)
            ),
            patch("sys.stdout", io.StringIO()),
        ):
            config_cmd._update_default_configs(str(dest_dir / "config.yaml"))

    def test_read_only_sources_can_be_copied_again_and_again(self):
        with tempfile.TemporaryDirectory() as td:
            source_dir, dest_dir = Path(td, "store"), Path(td, "pkgmgr")
            source_dir.mkdir()
            for version in ("one", "two"):
                source = source_dir / "defaults.yaml"
                source.unlink(missing_ok=True)
                source.write_text(f"version: {version}\n", encoding="utf-8")
                source.chmod(0o444)

                self._update_from(source_dir, dest_dir)

                copied = dest_dir / "defaults.yaml"
                self.assertEqual(
                    copied.read_text(encoding="utf-8"), f"version: {version}\n"
                )
                self.assertTrue(copied.stat().st_mode & 0o200)

    def test_a_linked_defaults_file_stays_a_link(self):
        with tempfile.TemporaryDirectory() as td:
            source_dir, dest_dir = Path(td, "store"), Path(td, "pkgmgr")
            dotfile = Path(td, "dotfiles.yaml")
            source_dir.mkdir()
            dest_dir.mkdir()
            dotfile.write_text("version: old\n", encoding="utf-8")
            (dest_dir / "defaults.yaml").symlink_to(dotfile)
            (source_dir / "defaults.yaml").write_text(
                "version: new\n", encoding="utf-8"
            )

            self._update_from(source_dir, dest_dir)

            self.assertTrue((dest_dir / "defaults.yaml").is_symlink())
            self.assertEqual(dotfile.read_text(encoding="utf-8"), "version: new\n")

    def test_prints_warning_and_returns_when_no_source_dir(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            home = root / "home"
            dest_cfg_dir = home / ".config" / "pkgmgr"
            dest_cfg_dir.mkdir(parents=True)
            user_config_path = str(dest_cfg_dir / "config.yaml")

            buf = io.StringIO()
            with (
                patch.object(
                    config_cmd, "_find_defaults_source_dir", return_value=None
                ),
                patch("sys.stdout", buf),
                patch.dict(os.environ, {"HOME": str(home)}),
            ):
                config_cmd._update_default_configs(user_config_path)

            out = buf.getvalue()
            self.assertIn("[WARN] No config directory found", out)


class UserConfigWriteTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "config.yaml"
        self.old = {
            "repositories": [{"provider": "p", "account": "a", "repository": "old"}]
        }
        self.path.write_text(yaml.dump(self.old), encoding="utf-8")
        self.path.chmod(0o640)

    def test_a_failing_write_keeps_the_old_config_whole_and_leaves_no_temp_file(self):
        with (
            patch("os.fsync", side_effect=OSError("disk full")),
            self.assertRaises(OSError),
        ):
            save_user_config({"repositories": []}, str(self.path))
        self.assertEqual(
            yaml.safe_load(self.path.read_text(encoding="utf-8")), self.old
        )
        self.assertEqual(os.listdir(self.path.parent), ["config.yaml"])
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o640)

    def test_a_delete_waits_for_the_lock_and_keeps_the_entry_added_meanwhile(self):
        added = {"provider": "p", "account": "a", "repository": "added"}
        with patch("sys.stdout", io.StringIO()):
            with user_config_lock(str(self.path)):
                worker = threading.Thread(
                    target=config_cmd.handle_config,
                    args=(
                        types.SimpleNamespace(
                            subcommand="delete",
                            all=False,
                            identifiers=["old"],
                            preview=False,
                            list=False,
                        ),
                        types.SimpleNamespace(user_config_path=str(self.path)),
                    ),
                )
                worker.start()
                worker.join(0.5)
                self.assertTrue(worker.is_alive())
                save_user_config(
                    {"repositories": [*self.old["repositories"], added]}, str(self.path)
                )
            worker.join(10)
        self.assertFalse(worker.is_alive())
        self.assertEqual(
            yaml.safe_load(self.path.read_text(encoding="utf-8")),
            {"repositories": [added]},
        )


if __name__ == "__main__":
    unittest.main()
