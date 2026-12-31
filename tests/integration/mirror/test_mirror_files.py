from __future__ import annotations

import unittest

import yaml

from tests.support.mirrors import MirrorCase

ONE = "git@one.example:me/proj.git"
TWO = "git@two.example:me/proj.git"
THREE = "git@three.example:me/proj.git"
HIDING = "https://two.example/me/proj/../proj.git"


class MirrorFileTests(MirrorCase):
    def setUp(self) -> None:
        super().setUp()
        self.entry = self.add("proj", {"origin": ONE})
        self.repo = self.checkout("proj")
        self.file = self.repo / "MIRRORS"

    def _merge(self, source: str, target: str, *options: str) -> tuple[int, str, str]:
        return self.pkgmgr("mirror", "merge", source, target, *options)

    def test_a_link_is_refused_and_its_target_stays_as_it_is(self) -> None:
        text = "# mine\nexport EDITOR=vim\n"
        target = self.root / "settings"
        target.write_text(text, encoding="utf-8")
        self.file.symlink_to(target)

        for command in (("merge", "config", "file"), ("setup",), ("list",)):
            with self.subTest(command=command):
                code, _, err = self.pkgmgr("mirror", *command, "proj")

                self.assertEqual(code, 1)
                self.assertIn(str(self.file), err)
                self.assertTrue(self.file.is_symlink())
                self.assertEqual(target.read_text(encoding="utf-8"), text)

    def test_a_link_that_leads_nowhere_is_refused_as_well(self) -> None:
        target = self.root / "created"
        self.file.symlink_to(target)

        self.assertEqual(self._merge("config", "file", "proj")[0], 1)

        self.assertFalse(target.exists())

    def test_a_file_that_is_no_text_is_refused_and_stays_as_it_is(self) -> None:
        self.file.write_bytes(b"\xff\xfe origin\n")

        code, _, err = self._merge("config", "file", "proj")

        self.assertEqual(code, 1)
        self.assertIn(str(self.file), err)
        self.assertEqual(self.file.read_bytes(), b"\xff\xfe origin\n")

    def test_a_character_that_could_hide_an_address_is_refused(self) -> None:
        for name, url in (
            ("backup", f"{TWO}\x1b[2K\x1b[G{ONE}"),
            ("backup\u202e", TWO),
        ):
            with self.subTest(name=name, url=url):
                self.file.write_text(f"# mine\n{name} {url}\n", encoding="utf-8")

                code, out, err = self.pkgmgr("mirror", "setup", "proj", typed="y\n")

                self.assertEqual(code, 1)
                self.assertIn("line 2", err)
                self.assertTrue((out + err).replace("\n", "").isprintable())

    def test_a_password_in_an_address_does_not_become_its_name(self) -> None:
        self.file.write_text("https://s3cret@two.example/me/proj.git\n", "utf-8")

        code, out, _ = self.pkgmgr("mirror", "list", "proj")

        self.assertEqual(code, 0)
        self.assertIn("two.example", out)
        self.assertNotIn("s3cret", out)

    def test_a_repository_that_is_not_cloned_gets_no_directory(self) -> None:
        later = self.add("later", {"origin": TWO})

        self.assertEqual(self._merge("config", "file", "--all")[0], 0)
        self.assertEqual(self._merge("config", "file", "later")[0], 1)
        later["mirrors"] = {}
        self.assertEqual(self._merge("config", "file", "later")[0], 1)

        self.assertEqual(self.file.read_text(encoding="utf-8"), f"origin {ONE}\n")
        self.assertFalse((self.repo.parent / "later").exists())

    def test_a_repository_without_mirrors_gets_no_file(self) -> None:
        self.entry["mirrors"] = {}

        self.assertEqual(self._merge("config", "file", "proj")[0], 0)

        self.assertFalse(self.file.exists())

    def test_a_merge_that_adds_nothing_keeps_every_byte(self) -> None:
        text = f"# where it lives\n\norigin   {ONE}\n"
        self.file.write_text(text, encoding="utf-8")

        self.assertEqual(self._merge("config", "file", "proj")[0], 0)

        self.assertEqual(self.file.read_text(encoding="utf-8"), text)

    def test_the_order_that_names_the_primary_mirror_is_kept(self) -> None:
        self.file.write_text(f"zeta {ONE}\nalpha {TWO}\n", encoding="utf-8")
        self.entry["mirrors"] = {"middle": THREE, "zeta": THREE}

        self.assertEqual(self._merge("config", "file", "proj")[0], 0)

        self.assertEqual(
            self.file.read_text(encoding="utf-8").splitlines(),
            [f"zeta {THREE}", f"alpha {TWO}", f"middle {THREE}"],
        )

    def test_a_merge_into_the_config_is_saved_only_when_it_adds_something(
        self,
    ) -> None:
        self.file.write_text(f"backup {TWO}\n", encoding="utf-8")

        self.assertEqual(self._merge("file", "config", "proj")[0], 0)

        saved = yaml.safe_load(self.config.read_text(encoding="utf-8"))
        self.assertEqual(
            saved["repositories"][0]["mirrors"], {"origin": ONE, "backup": TWO}
        )
        self.entry["mirrors"] = saved["repositories"][0]["mirrors"]
        self.config.write_text("# untouched\n", encoding="utf-8")
        self.assertEqual(self._merge("file", "config", "proj")[0], 0)
        self.assertEqual(self.config.read_text(encoding="utf-8"), "# untouched\n")

    def _saved_entries(self) -> list[dict]:
        return yaml.safe_load(self.config.read_text(encoding="utf-8"))["repositories"]

    def test_the_primary_mirror_of_the_config_survives_a_merge_into_it(self) -> None:
        self.entry["mirrors"] = {"zeta": ONE}
        self.file.write_text(f"alpha {TWO}\n", encoding="utf-8")

        self.assertEqual(self._merge("file", "config", "proj")[0], 0)

        self.assertEqual(
            list(self._saved_entries()[0]["mirrors"].items()),
            [("zeta", ONE), ("alpha", TWO)],
        )

    def test_a_merge_never_drops_a_line_of_the_file(self) -> None:
        text = f"backup {TWO}\nbackup {THREE}\n"
        self.file.write_text(text, encoding="utf-8")

        code, _, err = self._merge("config", "file", "proj")

        self.assertEqual(code, 1)
        self.assertIn("lines 1 and 2", err)
        self.assertEqual(self.file.read_text(encoding="utf-8"), text)

    def test_a_merge_keeps_a_git_mirror_that_the_file_takes_the_name_of(self) -> None:
        text = f"origin https://pypi.org/project/proj/\nbackup {TWO}\n"
        self.file.write_text(text, encoding="utf-8")

        code, out, _ = self._merge("file", "config", "proj")

        self.assertEqual(code, 0)
        self.assertRegex(out, rf"WARN\] origin stays {ONE}")
        self.assertEqual(
            self._saved_entries()[0]["mirrors"], {"origin": ONE, "backup": TWO}
        )

    def test_a_merge_takes_no_address_that_hides_where_it_leads(self) -> None:
        for address in (
            "https://two.example/me/proj/../../other/proj.git",
            "https://two.example/me/proj;key=/../../other/proj.git",
            "https://two.example?@other.example/me/proj.git",
        ):
            for options in ((), ("--preview",)):
                with self.subTest(address=address, options=options):
                    self.file.write_text(f"backup {address}\n", encoding="utf-8")

                    code, _, err = self._merge("file", "config", "proj", *options)

                    self.assertEqual(code, 1)
                    self.assertIn("nothing was done with it", err)
                    self.assertFalse(self.config.exists())

    def test_a_merge_leaves_an_address_that_the_config_already_has(self) -> None:
        own = "https://two.example/me/proj/../proj.git"
        self.entry["mirrors"] = {"origin": ONE, "own": own}
        self.file.write_text(f"own {own}\nbackup {TWO}\n", encoding="utf-8")

        self.assertEqual(self._merge("file", "config", "proj")[0], 0)

        self.assertEqual(
            self._saved_entries()[0]["mirrors"],
            {"origin": ONE, "own": own, "backup": TWO},
        )

    def test_setup_and_a_merge_know_an_address_of_the_config_by_any_name(self) -> None:
        self.entry["mirrors"] = {"origin": ONE, "own": HIDING}
        both = {"origin": ONE, "own": HIDING, "two.example": HIDING}
        for line, codes, merged in (
            (HIDING, (0, 0), both),
            (f"origin {HIDING}", (1, 1), None),
            (HIDING.replace("two", "three"), (1, 1), None),
        ):
            with self.subTest(line=line):
                self.config.unlink(missing_ok=True)
                self.file.write_text(f"{line}\n", encoding="utf-8")

                setup, _, _ = self.pkgmgr("mirror", "setup", "proj")
                merge, _, err = self._merge("file", "config", "proj")

                self.assertEqual((setup, merge), codes, err)
                saved = self.config.exists() and self._saved_entries()[0]["mirrors"]
                self.assertEqual(saved or None, merged)

    def test_an_entry_with_only_a_directory_is_found_again(self) -> None:
        self.file.write_text(f"backup {TWO}\n", encoding="utf-8")
        entry = {"directory": str(self.repo), "mirrors": {"origin": ONE}}
        other = {"directory": str(self.root), "mirrors": {"origin": THREE}}
        self.repos[:] = [entry]
        self.config.write_text(
            yaml.safe_dump({"repositories": [other, entry]}), encoding="utf-8"
        )

        self.assertEqual(self._merge("file", "config", "--all")[0], 0)

        self.assertEqual(
            self._saved_entries(),
            [other, {**entry, "mirrors": {"origin": ONE, "backup": TWO}}],
        )

    def test_a_merge_into_the_config_answers_the_question_of_setup(self) -> None:
        self.file.write_text(f"backup {TWO}\n", encoding="utf-8")
        self.assertEqual(self.pkgmgr("mirror", "setup", "proj")[0], 1)

        self._merge("file", "config", "proj")
        saved = yaml.safe_load(self.config.read_text(encoding="utf-8"))
        self.entry["mirrors"] = saved["repositories"][0]["mirrors"]

        self.assertEqual(self.pkgmgr("mirror", "setup", "proj")[0], 0)

    def test_a_preview_shows_the_result_and_writes_nothing(self) -> None:
        self.file.write_text(f"backup {TWO}\n", encoding="utf-8")

        for source, target in (("config", "file"), ("file", "config")):
            with self.subTest(target=target):
                code, out, _ = self._merge(source, target, "proj", "--preview")

                self.assertEqual(code, 0)
                self.assertIn(ONE, out)
                self.assertIn(TWO, out)
        self.assertEqual(self.file.read_text(encoding="utf-8"), f"backup {TWO}\n")
        self.assertFalse(self.config.exists())

    def test_source_and_target_must_differ(self) -> None:
        self.assertEqual(self._merge("file", "file", "proj")[0], 2)

    def test_list_shows_the_wanted_source(self) -> None:
        self.file.write_text(f"backup {TWO}\n", encoding="utf-8")

        for source, shown, hidden in (
            ("config", [ONE], [TWO]),
            ("file", [TWO], [ONE]),
            ("all", [ONE, TWO], []),
        ):
            with self.subTest(source=source):
                argv = ("mirror", "list", "proj", "--source", source)
                code, out, _ = self.pkgmgr(*argv)

                self.assertEqual(code, 0)
                for url in shown:
                    self.assertIn(url, out)
                for url in hidden:
                    self.assertNotIn(url, out)

    def test_diff_names_every_difference(self) -> None:
        self.entry["mirrors"] = {"same": ONE, "moved": TWO, "mine": THREE}
        text = f"same {ONE}\nmoved {THREE}\ntheirs {TWO}\n"
        self.file.write_text(text, encoding="utf-8")

        code, out, _ = self.pkgmgr("mirror", "diff", "proj")

        self.assertEqual(code, 0)
        self.assertRegex(out, r"ONLY IN CONFIG\] +mine: ")
        self.assertRegex(out, r"ONLY IN FILE\] +theirs: ")
        self.assertRegex(out, r"URL MISMATCH\] +moved:")
        self.assertNotIn("same", out)

    def test_diff_says_when_both_agree(self) -> None:
        self.file.write_text(f"origin {ONE}\n", encoding="utf-8")

        self.assertIn("in sync", self.pkgmgr("mirror", "diff", "proj")[1])

    def test_an_unreadable_file_does_not_hide_the_other_repositories(self) -> None:
        self.file.symlink_to(self.root)
        self.add("two", {"origin": TWO})

        for command in ("list", "diff"):
            with self.subTest(command=command):
                code, out, err = self.pkgmgr("mirror", command, "--all")

                self.assertEqual(code, 1)
                self.assertIn(TWO, out)
                self.assertIn("proj", err)


if __name__ == "__main__":
    unittest.main()
