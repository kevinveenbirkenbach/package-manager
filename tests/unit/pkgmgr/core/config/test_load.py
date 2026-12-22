from __future__ import annotations

import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

import yaml

from pkgmgr.core.config import load
from pkgmgr.core.config.load import (
    _deep_merge,
    _load_defaults_from_package_or_project,
    _load_layer_dir,
    _merge_repo_lists,
    load_config,
    load_user_config,
)

LAYER_REPO = {"provider": "p", "account": "a", "repository": "r"}


class DeepMergeTests(unittest.TestCase):
    def test_deep_merge_overrides_scalars_and_merges_dicts(self):
        base = {"a": 1, "b": {"x": 1, "y": 2}, "c": {"k": 1}}
        override = {"a": 2, "b": {"y": 99, "z": 3}, "c": 7}
        merged = _deep_merge(base, override)

        self.assertEqual(merged["a"], 2)
        self.assertEqual(merged["b"]["x"], 1)
        self.assertEqual(merged["b"]["y"], 99)
        self.assertEqual(merged["b"]["z"], 3)
        self.assertEqual(merged["c"], 7)


class MergeRepoListsTests(unittest.TestCase):
    def test_merge_repo_lists_adds_new_repo_and_tracks_category(self):
        base = []
        new = [{"provider": "github", "account": "a", "repository": "r", "x": 1}]
        _merge_repo_lists(base, new, category_name="cat1")

        self.assertEqual(len(base), 1)
        self.assertEqual(base[0]["provider"], "github")
        self.assertEqual(base[0]["x"], 1)
        self.assertIn("category_files", base[0])
        self.assertIn("cat1", base[0]["category_files"])

    def test_merge_repo_lists_merges_existing_repo_fields(self):
        base = [
            {
                "provider": "github",
                "account": "a",
                "repository": "r",
                "x": 1,
                "d": {"a": 1},
            }
        ]
        new = [
            {
                "provider": "github",
                "account": "a",
                "repository": "r",
                "x": 2,
                "d": {"b": 2},
            }
        ]
        _merge_repo_lists(base, new, category_name="cat2")

        self.assertEqual(len(base), 1)
        self.assertEqual(base[0]["x"], 2)
        self.assertEqual(base[0]["d"]["a"], 1)
        self.assertEqual(base[0]["d"]["b"], 2)
        self.assertIn("cat2", base[0]["category_files"])

    def test_merge_repo_lists_incomplete_key_appends(self):
        base = []
        new = [{"foo": "bar"}]  # no provider/account/repository
        _merge_repo_lists(base, new, category_name="cat")

        self.assertEqual(len(base), 1)
        self.assertEqual(base[0]["foo"], "bar")
        self.assertIn("cat", base[0].get("category_files", []))


class LoadLayerDirTests(unittest.TestCase):
    def test_load_layer_dir_merges_directories_and_repos_across_files_sorted(self):
        with tempfile.TemporaryDirectory() as td:
            cfg_dir = Path(td)

            # 10_b.yaml should be applied after 01_a.yaml due to name sorting
            (cfg_dir / "01_a.yaml").write_text(
                yaml.safe_dump(
                    {
                        "directories": {"repositories": "/opt/Repos"},
                        "repositories": [
                            {
                                "provider": "github",
                                "account": "a",
                                "repository": "r1",
                                "x": 1,
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            (cfg_dir / "10_b.yaml").write_text(
                yaml.safe_dump(
                    {
                        "directories": {"binaries": "/usr/local/bin"},
                        "repositories": [
                            {
                                "provider": "github",
                                "account": "a",
                                "repository": "r1",
                                "x": 2,
                            },
                            {"provider": "github", "account": "a", "repository": "r2"},
                        ],
                    }
                ),
                encoding="utf-8",
            )

            defaults = _load_layer_dir(cfg_dir, skip_filename="config.yaml")

            self.assertEqual(defaults["directories"]["repositories"], "/opt/Repos")
            self.assertEqual(defaults["directories"]["binaries"], "/usr/local/bin")

            # r1 merged: x becomes 2 and has category_files including both stems
            repos = defaults["repositories"]
            self.assertEqual(len(repos), 2)
            r1 = next(r for r in repos if r["repository"] == "r1")
            self.assertEqual(r1["x"], 2)
            self.assertIn("01_a", r1.get("category_files", []))
            self.assertIn("10_b", r1.get("category_files", []))

    def test_load_layer_dir_skips_config_yaml(self):
        with tempfile.TemporaryDirectory() as td:
            cfg_dir = Path(td)
            (cfg_dir / "config.yaml").write_text(
                yaml.safe_dump({"directories": {"x": 1}}), encoding="utf-8"
            )
            (cfg_dir / "defaults.yaml").write_text(
                yaml.safe_dump({"directories": {"x": 2}}), encoding="utf-8"
            )

            defaults = _load_layer_dir(cfg_dir, skip_filename="config.yaml")
            # only defaults.yaml should apply
            self.assertEqual(defaults["directories"]["x"], 2)


class DefaultsFromPackageOrProjectTests(unittest.TestCase):
    def test_defaults_from_pkg_root_config_wins(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            pkg_root = root / "site-packages" / "pkgmgr"
            cfg_dir = pkg_root / "config"
            cfg_dir.mkdir(parents=True)

            (cfg_dir / "defaults.yaml").write_text(
                yaml.safe_dump(
                    {"directories": {"repositories": "/opt/Repos"}, "repositories": []}
                ),
                encoding="utf-8",
            )

            fake_pkgmgr = types.SimpleNamespace(__file__=str(pkg_root / "__init__.py"))
            with patch.dict(sys.modules, {"pkgmgr": fake_pkgmgr}):
                defaults = _load_defaults_from_package_or_project()

            self.assertEqual(defaults["directories"]["repositories"], "/opt/Repos")

    def test_defaults_from_repo_root_src_layout(self):
        with tempfile.TemporaryDirectory() as td:
            repo_root = Path(td) / "repo"
            pkg_root = repo_root / "src" / "pkgmgr"
            cfg_dir = repo_root / "config"
            cfg_dir.mkdir(parents=True)
            pkg_root.mkdir(parents=True)

            (cfg_dir / "defaults.yaml").write_text(
                yaml.safe_dump(
                    {"directories": {"binaries": "/usr/local/bin"}, "repositories": []}
                ),
                encoding="utf-8",
            )

            fake_pkgmgr = types.SimpleNamespace(__file__=str(pkg_root / "__init__.py"))
            with patch.dict(sys.modules, {"pkgmgr": fake_pkgmgr}):
                defaults = _load_defaults_from_package_or_project()

            self.assertEqual(defaults["directories"]["binaries"], "/usr/local/bin")

    def test_defaults_returns_empty_when_no_config_found(self):
        with tempfile.TemporaryDirectory() as td:
            pkg_root = Path(td) / "site-packages" / "pkgmgr"
            pkg_root.mkdir(parents=True)
            fake_pkgmgr = types.SimpleNamespace(__file__=str(pkg_root / "__init__.py"))

            with patch.dict(sys.modules, {"pkgmgr": fake_pkgmgr}):
                defaults = _load_defaults_from_package_or_project()

            self.assertEqual(defaults, {"directories": {}, "repositories": []})


class LoadConfigIntegrationUnitTests(unittest.TestCase):
    def test_load_config_prefers_user_dir_defaults_over_package_defaults(self):
        with tempfile.TemporaryDirectory() as td:
            home = Path(td) / "home"
            user_cfg_dir = home / ".config" / "pkgmgr"
            user_cfg_dir.mkdir(parents=True)
            user_config_path = str(user_cfg_dir / "config.yaml")

            # user dir defaults exist -> should be used, package fallback must not matter
            (user_cfg_dir / "aa.yaml").write_text(
                yaml.safe_dump({"directories": {"repositories": "/USER/Repos"}}),
                encoding="utf-8",
            )
            (user_cfg_dir / "config.yaml").write_text(
                yaml.safe_dump({"directories": {"binaries": "/USER/bin"}}),
                encoding="utf-8",
            )

            with patch.dict(os.environ, {"HOME": str(home)}):
                merged = load_config(user_config_path)

            self.assertEqual(merged["directories"]["repositories"], "/USER/Repos")
            self.assertEqual(merged["directories"]["binaries"], "/USER/bin")

    def test_load_config_falls_back_to_package_when_user_dir_has_no_defaults(self):
        with tempfile.TemporaryDirectory() as td:
            home = Path(td) / "home"
            user_cfg_dir = home / ".config" / "pkgmgr"
            user_cfg_dir.mkdir(parents=True)
            user_config_path = str(user_cfg_dir / "config.yaml")

            # Only user config exists, no other yaml defaults
            (user_cfg_dir / "config.yaml").write_text(
                yaml.safe_dump({"directories": {"x": 1}}), encoding="utf-8"
            )

            # Provide package defaults via fake pkgmgr + pkg_root/config
            root = Path(td) / "site-packages"
            pkg_root = root / "pkgmgr"
            cfg_dir = pkg_root / "config"
            pkg_root.mkdir(parents=True)
            cfg_dir.mkdir(parents=True)

            (cfg_dir / "defaults.yaml").write_text(
                yaml.safe_dump(
                    {"directories": {"repositories": "/PKG/Repos"}, "repositories": []}
                ),
                encoding="utf-8",
            )

            fake_pkgmgr = types.SimpleNamespace(__file__=str(pkg_root / "__init__.py"))
            with (
                patch.dict(sys.modules, {"pkgmgr": fake_pkgmgr}),
                patch.dict(os.environ, {"HOME": str(home)}),
            ):
                merged = load_config(user_config_path)

            # directories are merged: defaults then user
            self.assertEqual(merged["directories"]["repositories"], "/PKG/Repos")
            self.assertEqual(merged["directories"]["x"], 1)
            self.assertIn("repositories", merged)
            self.assertIsInstance(merged["repositories"], list)


class ReadOnlyHomeTests(unittest.TestCase):
    @unittest.skipIf(os.geteuid() == 0, "root ignores directory permissions")
    def test_missing_dir_under_read_only_parent_yields_defaults_and_writes_nothing(
        self,
    ):
        with tempfile.TemporaryDirectory() as td:
            empty_dir = Path(td) / "empty"
            empty_dir.mkdir()
            expected = load_config(str(empty_dir / "config.yaml"))

            parent = Path(td) / "home" / ".config"
            parent.mkdir(parents=True)
            parent.chmod(0o500)
            try:
                merged = load_config(str(parent / "pkgmgr" / "config.yaml"))
            finally:
                parent.chmod(0o700)

            self.assertEqual(merged, expected)
            self.assertEqual(list(parent.iterdir()), [])

    def test_dangling_config_dir_symlink_is_an_error(self):
        with tempfile.TemporaryDirectory() as td:
            link = Path(td) / "pkgmgr"
            link.symlink_to(Path(td) / "unmounted")
            with self.assertRaises(FileNotFoundError):
                load_config(str(link / "config.yaml"))

    def test_dangling_ancestor_symlink_is_an_error(self):
        with tempfile.TemporaryDirectory() as td:
            link = Path(td) / "config"
            link.symlink_to(Path(td) / "unmounted")
            with self.assertRaises(FileNotFoundError):
                load_config(str(link / "pkgmgr" / "config.yaml"))

    @unittest.skipIf(os.geteuid() == 0, "root ignores directory permissions")
    def test_config_under_an_inaccessible_ancestor_is_an_error(self):
        with tempfile.TemporaryDirectory() as td:
            locked = Path(td) / "locked"
            (locked / "pkgmgr").mkdir(parents=True)
            locked.chmod(0o000)
            try:
                with self.assertRaises(PermissionError):
                    load_config(str(locked / "pkgmgr" / "config.yaml"))
            finally:
                locked.chmod(0o700)

    @unittest.skipIf(os.geteuid() == 0, "root ignores directory permissions")
    def test_config_dir_without_search_permission_is_an_error(self):
        with tempfile.TemporaryDirectory() as td:
            config_dir = Path(td) / "pkgmgr"
            config_dir.mkdir()
            (config_dir / "config.yaml").write_text(
                "directories:\n  repositories: /srv/repos\n", encoding="utf-8"
            )
            config_dir.chmod(0o400)
            try:
                with self.assertRaises(PermissionError):
                    load_config(str(config_dir / "config.yaml"))
            finally:
                config_dir.chmod(0o700)

    def test_self_looping_symlink_beside_the_config_is_ignored(self):
        with tempfile.TemporaryDirectory() as td:
            config_dir = Path(td) / "pkgmgr"
            config_dir.mkdir()
            (config_dir / "config.yaml").write_text(
                "directories:\n  repositories: /srv/repos\n", encoding="utf-8"
            )
            (config_dir / "notes.txt").symlink_to("notes.txt")

            config = load_config(str(config_dir / "config.yaml"))

            self.assertEqual(config["directories"]["repositories"], "/srv/repos")

    def test_config_dir_that_is_a_file_is_an_error(self):
        with tempfile.TemporaryDirectory() as td:
            occupied = Path(td) / "pkgmgr"
            occupied.write_text("", encoding="utf-8")
            with self.assertRaises(NotADirectoryError):
                load_config(str(occupied / "config.yaml"))


class LoadUserConfigTests(unittest.TestCase):
    def test_absent_file_is_empty(self):
        with tempfile.TemporaryDirectory() as td:
            self.assertEqual(load_user_config(str(Path(td) / "config.yaml")), {})

    def test_mapping_is_returned(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "config.yaml"
            path.write_text("directories:\n  repositories: /srv\n", encoding="utf-8")
            self.assertEqual(
                load_user_config(str(path)),
                {"directories": {"repositories": "/srv"}},
            )

    def test_invalid_content_raises_and_the_file_stays(self):
        cases = (
            (b"a: [1,\nb: }{", yaml.YAMLError),
            (b"\xff\xfe\x00\x80x: 1", UnicodeDecodeError),
            (b"- one\n- two\n", TypeError),
        )
        for content, error in cases:
            with (
                self.subTest(error=error.__name__),
                tempfile.TemporaryDirectory() as td,
            ):
                path = Path(td) / "config.yaml"
                path.write_bytes(content)
                with self.assertRaises(error):
                    load_user_config(str(path))
                self.assertEqual(path.read_bytes(), content)

    def test_config_add_refuses_a_broken_config(self):
        from pkgmgr.actions.config.add import _load_user_config

        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "config.yaml"
            path.write_text("a: [1,\nb: }{", encoding="utf-8")
            with self.assertRaises(yaml.YAMLError):
                _load_user_config(str(path))

    def test_mirror_merge_refuses_a_broken_config_and_keeps_it(self):
        from pkgmgr.actions.mirror.merge_cmd import merge_mirrors

        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "config.yaml"
            path.write_bytes(b"a: [1,\nb: }{")
            with self.assertRaises(yaml.YAMLError):
                merge_mirrors(
                    selected_repos=[],
                    repositories_base_dir=td,
                    all_repos=[],
                    source="file",
                    target="config",
                    preview=False,
                    user_config_path=str(path),
                )
            self.assertEqual(path.read_bytes(), b"a: [1,\nb: }{")

    def test_repository_create_refuses_a_broken_config_and_keeps_it(self):
        from pkgmgr.actions.repository.create.config_writer import ConfigRepoWriter

        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "config.yaml"
            path.write_bytes(b"a: [1,\nb: }{")
            writer = ConfigRepoWriter(
                config_merged={"repositories": []},
                user_config_path=str(path),
                bin_dir=td,
            )
            with self.assertRaises(yaml.YAMLError):
                writer.ensure_repo_entry(
                    host="github.com",
                    port=None,
                    owner="owner",
                    name="name",
                    homepage="https://github.com/owner/name",
                    preview=False,
                )
            self.assertEqual(path.read_bytes(), b"a: [1,\nb: }{")


class ShippedLoaderTests(unittest.TestCase):
    def test_both_loaders_read_the_shipped_defaults_alike(self):
        shipped = Path(load.__file__).parents[2] / "config"
        files = sorted(shipped.glob("*.y*ml"))
        self.assertTrue(files)
        for path in files:
            with self.subTest(path=path.name):
                text = path.read_text(encoding="utf-8")
                self.assertEqual(
                    repr(yaml.load(text, Loader=load.SHIPPED_LOADER)),
                    repr(yaml.load(text, Loader=yaml.SafeLoader)),
                )

    def test_only_the_shipped_defaults_are_read_with_libyaml(self):
        used: dict[str, type] = {}

        def spy(stream, Loader):
            used[Path(stream.name).name] = Loader
            return Loader(stream).get_single_data()

        with (
            tempfile.TemporaryDirectory() as td,
            patch.object(load.yaml, "load", side_effect=spy),
        ):
            for name in ("layer.yaml", "config.yaml"):
                (Path(td) / name).write_text("directories: {}\n", encoding="utf-8")
            load_config(str(Path(td) / "config.yaml"))

        self.assertIs(
            load.SHIPPED_LOADER, getattr(yaml, "CSafeLoader", yaml.SafeLoader)
        )
        self.assertEqual(
            used,
            {
                "defaults.yaml": load.SHIPPED_LOADER,
                "layer.yaml": yaml.SafeLoader,
                "config.yaml": yaml.SafeLoader,
            },
        )

    def test_a_trailing_tab_in_a_user_layer_is_still_an_error(self):
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / "layer.yaml").write_text("a: b\t\n", encoding="utf-8")
            with self.assertRaisesRegex(yaml.YAMLError, "cannot start any token"):
                load_config(str(Path(td) / "config.yaml"))


class PackageDefaultKeysTests(unittest.TestCase):
    def _load(self, files: dict[str, dict]) -> dict:
        with tempfile.TemporaryDirectory() as td:
            for name, data in files.items():
                (Path(td) / name).write_text(yaml.safe_dump(data), encoding="utf-8")
            return load_config(str(Path(td) / "config.yaml"))

    def test_empty_user_dir_gets_worktree_hooks(self):
        self.assertEqual(self._load({})["worktree_hooks"], {})

    def test_layer_with_only_repositories_keeps_worktree_hooks(self):
        merged = self._load({"defaults.yaml": {"repositories": [LAYER_REPO]}})

        self.assertEqual(merged["worktree_hooks"], {})
        self.assertEqual(merged["repositories"][0]["repository"], "r")

    def test_layers_deep_merge_other_keys(self):
        merged = self._load(
            {
                "a.yaml": {
                    "repositories": [LAYER_REPO],
                    "worktree_hooks": {"h/o/a": {"worktree-init": ["a"]}},
                },
                "b.yaml": {"worktree_hooks": {"h/o/b": {"worktree-init": ["b"]}}},
            }
        )

        self.assertEqual(set(merged["worktree_hooks"]), {"h/o/a", "h/o/b"})

    def test_user_config_sets_worktree_hooks(self):
        hooks = {"h/o/r": {"worktree-fini": ["/bin/true"]}}

        merged = self._load({"config.yaml": {"worktree_hooks": hooks}})

        self.assertEqual(merged["worktree_hooks"], hooks)


if __name__ == "__main__":
    unittest.main()
