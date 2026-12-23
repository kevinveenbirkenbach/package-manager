from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import yaml

from pkgmgr.core.config import load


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
            load.load_config(str(Path(td) / "config.yaml"))

        self.assertEqual(
            load.SHIPPED_LOADER is not yaml.SafeLoader, yaml.__with_libyaml__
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
                load.load_config(str(Path(td) / "config.yaml"))


if __name__ == "__main__":
    unittest.main()
