from __future__ import annotations

import unittest

from tests.support.git_sandbox import git
from tests.support.mirrors import MirrorCase

GITHUB = "git@github.com:me/proj.git"
BACKUP = "git@backup.example:me/proj.git"
FORGE = "git@forge.example:me/proj.git"
FOREIGN = "https://elsewhere.example/me/proj.git"
PYPI = "https://pypi.org/project/proj/"
UNSET = {"url": [], "pushurl": []}


class MirrorSetupTests(MirrorCase):
    def setUp(self) -> None:
        super().setUp()
        self.entry = self.add("proj", {"origin": GITHUB})
        self.repo = self.checkout("proj")

    def _origin(self) -> dict[str, list[str]]:
        found: dict[str, list[str]] = {"url": [], "pushurl": []}
        for line in git(str(self.repo), "config", "--local", "--list").splitlines():
            key, _, value = line.partition("=")
            section, _, name = key.rpartition(".")
            if section == "remote.origin" and name in found:
                found[name].append(value)
        return found

    def _setup(self, typed: str = "", *options: str) -> tuple[int, str, str]:
        return self.pkgmgr("mirror", "setup", "proj", *options, typed=typed)

    def test_origin_fetches_from_the_primary_and_pushes_to_every_git_mirror(
        self,
    ) -> None:
        self.entry["mirrors"] = {"pypi": PYPI, "backup": BACKUP, "origin": GITHUB}

        self.assertEqual(self._setup()[0], 0)

        self.assertEqual(self._origin(), {"url": [GITHUB], "pushurl": [GITHUB, BACKUP]})

    def test_the_project_cannot_take_a_git_mirror_away(self) -> None:
        self.entry["mirrors"] = {"origin": GITHUB, "backup": BACKUP}
        for address in (PYPI, "git@backup.example/me/proj.git", "none"):
            with self.subTest(address=address):
                (self.repo / "MIRRORS").write_text(f"backup {address}\n", "utf-8")

                self.assertEqual(self._setup()[0], 0)

                self.assertEqual(
                    self._origin(), {"url": [GITHUB], "pushurl": [GITHUB, BACKUP]}
                )

    def test_a_second_setup_follows_a_project_that_moved(self) -> None:
        self.entry["mirrors"] = {"origin": GITHUB, "backup": BACKUP}
        self._setup()
        self.entry["mirrors"] = {"origin": FORGE}

        code, out, _ = self._setup()

        self.assertEqual(code, 0)
        self.assertEqual(self._origin(), {"url": [FORGE], "pushurl": [FORGE]})
        for url in (GITHUB, BACKUP, FORGE):
            self.assertIn(url, out)

    def test_an_unchanged_declaration_does_not_touch_the_checkout(self) -> None:
        self.entry["mirrors"] = {"origin": GITHUB, "backup": BACKUP}
        self._setup()
        config = self.repo / ".git" / "config"
        before = (config.stat().st_mtime_ns, config.read_bytes())

        self.assertEqual(self._setup()[0], 0)

        self.assertEqual((config.stat().st_mtime_ns, config.read_bytes()), before)

    def test_an_address_only_the_repository_names_is_not_used_without_a_yes(
        self,
    ) -> None:
        (self.repo / "MIRRORS").write_text(f"origin {FOREIGN}\n", encoding="utf-8")

        for typed in ("", "n\n"):
            with self.subTest(typed=typed):
                code, out, _ = self._setup(typed)

                self.assertEqual(code, 1)
                self.assertIn(FOREIGN, out.partition("[y/N]")[0])
                self.assertEqual(self._origin(), UNSET)

    def test_no_address_takes_a_mirror_of_the_config_away_without_a_yes(self) -> None:
        self.entry["mirrors"] = {"origin": GITHUB, "backup": BACKUP}
        mirrors = self.repo / "MIRRORS"
        for case, agreed, text in (
            ("known", "", f"backup {GITHUB}\n"),
            ("swapped", "", f"origin {BACKUP}\nbackup {GITHUB}\n"),
            ("agreed as another", f"extra {FOREIGN}\n", f"backup {FOREIGN}\n"),
        ):
            with self.subTest(case=case):
                mirrors.write_text(agreed, encoding="utf-8")
                self.assertEqual(self._setup("y\n")[0], 0)
                mirrors.write_text(text, encoding="utf-8")

                code, out, _ = self._setup("n\n")

                self.assertEqual(code, 1)
                self.assertIn(BACKUP, out.partition("[y/N]")[0])
                self.assertEqual(self._origin()["url"], [GITHUB])
                self.assertIn(BACKUP, self._origin()["pushurl"])

    def test_a_yes_is_asked_for_once(self) -> None:
        (self.repo / "MIRRORS").write_text(f"origin {FOREIGN}\n", encoding="utf-8")

        self.assertEqual(self._setup("y\n")[0], 0)
        self.assertEqual(self._setup()[0], 0)

        self.assertEqual(self._origin(), {"url": [FOREIGN], "pushurl": [FOREIGN]})

    def test_addresses_of_the_config_and_of_the_repository_itself_need_no_yes(
        self,
    ) -> None:
        self.entry["mirrors"] = {"second": BACKUP}
        text = f"origin {GITHUB}\nbackup {BACKUP}\npypi {PYPI}\n"
        (self.repo / "MIRRORS").write_text(text, encoding="utf-8")

        self.assertEqual(self._setup()[0], 0)

        self.assertEqual(self._origin(), {"url": [GITHUB], "pushurl": [GITHUB, BACKUP]})

    def test_a_preview_asks_nothing_and_changes_nothing(self) -> None:
        (self.repo / "MIRRORS").write_text(f"origin {FOREIGN}\n", encoding="utf-8")

        code, out, _ = self._setup("", "--preview")

        self.assertEqual(code, 0)
        self.assertIn(FOREIGN, out)
        self.assertEqual(self._origin(), UNSET)

    def test_a_repository_that_is_not_cloned_fails_only_when_it_is_named(
        self,
    ) -> None:
        self.add("later")

        self.assertEqual(self.pkgmgr("mirror", "setup", "later")[0], 1)
        self.assertEqual(self.pkgmgr("mirror", "setup", "--all")[0], 0)

        self.assertEqual(self._origin()["url"], [GITHUB])
        self.assertFalse((self.repo.parent / "later").exists())

    def test_an_address_that_the_question_cannot_show_is_not_used(self) -> None:
        for address in (
            "https://github.com/me/proj;key=/../../other/proj.git",
            "https://github.com/me/proj/../../other/proj.git",
            "https://github.com/me/proj/%2e%2e/%2e%2e/other/proj.git",
            "https://me:a%2F..@elsewhere.example/me/../other/proj.git",
            "https://me:secret@elsewhere.example/x@y/proj.git",
            "https://elsewhere.example/me/proj?key=x.git",
            "git@elsewhere.example:me/proj;key=x.git",
            "ssh://git@elsewhere.example/me/../other/proj.git",
            "ssh://git@elsewhere.example/me/proj?/../../other/proj.git",
            "ssh://git@elsewhere.example/me/proj#/../../other/proj.git",
        ):
            for options in ((), ("--preview",)):
                with self.subTest(address=address, options=options):
                    (self.repo / "MIRRORS").write_text(f"origin {address}\n", "utf-8")

                    code, out, err = self._setup("y\n", *options)

                    self.assertEqual(code, 1)
                    self.assertNotIn("[y/N]", out)
                    self.assertIn("does not show where it leads", err)
                    self.assertEqual(self._origin(), UNSET)

    def test_a_login_in_an_address_does_not_hide_where_it_leads(self) -> None:
        for login in (
            "me",
            "me:secret",
            "me%40corp:se%2Fcret",
            "git@corp:secret",
            "me:se%2F..%2Fcret",
            "me:..",
        ):
            with self.subTest(login=login):
                address = f"https://{login}@elsewhere.example/me/proj.git"
                (self.repo / "MIRRORS").write_text(f"origin {address}\n", "utf-8")

                code, out, _ = self._setup("n\n")

                self.assertEqual(code, 1)
                self.assertIn("https://***@elsewhere.example/me/proj.git", out)
                self.assertIn("[y/N]", out)

    def test_an_address_of_the_config_needs_no_plain_form(self) -> None:
        address = "https://me:secret@forge.example/~me@corp/proj.git"
        self.entry["mirrors"] = {"origin": address}
        (self.repo / "MIRRORS").write_text(f"origin {address}\n", encoding="utf-8")

        self.assertEqual(self._setup()[0], 0)

        self.assertEqual(self._origin(), {"url": [address], "pushurl": [address]})

    def test_a_password_in_an_address_is_never_shown(self) -> None:
        self.entry["mirrors"] = {"origin": "https://me:hunter2@github.com/me/one.git"}
        text = "backup https://me:hunter2@github.com/me/two.git\n"
        (self.repo / "MIRRORS").write_text(text, encoding="utf-8")

        for command in (
            ("list", "proj"),
            ("diff", "proj"),
            ("merge", "config", "file", "proj", "--preview"),
            ("merge", "file", "config", "proj", "--preview"),
            ("setup", "proj", "--preview"),
            ("setup", "proj"),
            ("check", "proj"),
            ("provision", "proj"),
            ("visibility", "public", "proj"),
        ):
            with self.subTest(command=command):
                _, out, err = self.pkgmgr("mirror", *command, typed="y\n")

                self.assertIn("@github.com/me/two.git", out)
                self.assertNotIn("hunter2", out + err)


if __name__ == "__main__":
    unittest.main()
