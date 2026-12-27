from __future__ import annotations

import os
import unittest
from itertools import product
from unittest.mock import patch

import yaml

from tests.integration.cli.add._case import AddCase

GOOD = "https://github.com/alice/good"
FORMS = (
    "https://github.com/alice/mytool",
    "git@github.com:alice/mytool",
    "ssh://git@github.com/alice/mytool",
    "github.com/alice/mytool",
)
PREVIEWS = ((), ("--preview",))
NAMES = ("provider", "account", "repository")
TOKEN = "t0ken"
REFUSED = (
    f"https://alice:{TOKEN}@github.com/alice/mytool",
    f"https://{TOKEN}@github.com/alice/mytool",
    f"https://github.com/alice/mytool?access={TOKEN}",
    f"https://github.com/alice/mytool#{TOKEN}",
    f"https://github.com/alice/mytool;{TOKEN}",
    f"https://github.com:{TOKEN}@evil.example/alice/mytool",
    f"https://github.com/alice/mytool?user=me@example.org&access_token={TOKEN}",
    f"https://github.com/alice/mytool?access_token=me@{TOKEN}",
    f"https://github.com?access_token=me@{TOKEN}",
    f"https://github.com?access_token=me@{TOKEN}/x",
    f"https://alice:{TOKEN}%40github.com/alice/mytool",
    f"github.com/alice/mytool?access_token={TOKEN}",
    f"mytool?access_token=me@{TOKEN}/x",
    f"https://github.com/alice/mytool&access_token={TOKEN}",
    f"https://github.com/alice/mytool%3Faccess_token={TOKEN}",
    "ssh://alice@github.com/alice/mytool",
    "http://github.com/alice/mytool",
    "file:///srv/alice/mytool",
    "https://github.com:8443/alice/mytool",
    "https://github.com/../mytool",
    "https://github.com/alice/-mytool",
    "git@-oProxyCommand=x:alice/mytool",
    "git@github.com:alice/.git",
    "https://github.com/alice/my tool",
    "https://github.com/alice/mytool\x1b[2J",
    "https://github.com/alice/mytool\n",
    "https://github.com/alice/mytool/issues",
    "https://github.com/alice",
)


class AddressTests(AddCase):
    def test_every_form_of_an_address_gives_one_entry(self) -> None:
        forms = [f"{form}{end}" for form, end in product(FORMS, ("", ".git"))]
        for form in forms:
            with self.subTest(form=form):
                self.config.unlink(missing_ok=True)

                self.assertEqual(self._add(form)[0], 0)

                entry = self._entries()[0]
                named = [entry[key] for key in ("provider", "account", "repository")]
                self.assertEqual(named, ["github.com", "alice", "mytool"])
        self.assertEqual(self._add(*forms)[0], 0)
        self.assertEqual(len(self._entries()), 1)

    def test_the_port_is_kept(self) -> None:
        self._serve("port", "alice/mytool")
        address = "ssh://git@github.com:2222/alice/mytool.git"

        self.assertEqual(self._add(address)[0], 0)
        self.assertEqual(str(self._entries()[0]["port"]), "2222")
        self.assertEqual(self._run("clone", "mytool")[0], 0)

        self.assertTrue((self._clone_of("alice/mytool") / ".git").is_dir())

    def test_the_port_of_another_server_is_refused(self) -> None:
        self._add("github.com/alice/mytool")
        before = self.config.read_bytes()

        for command in (("config", "add"), ("clone",)):
            with self.subTest(command=command):
                code, _, err = self._run(
                    *command, "ssh://git@github.com:2222/alice/mytool"
                )

                self.assertEqual(code, 2)
                self.assertIn("port", err)
        self.assertEqual(self.config.read_bytes(), before)
        self.assertFalse(self.base.exists())

    def test_capital_letters_and_dots_are_kept(self) -> None:
        self._add(
            "https://github.com/Alice/My.Tool.git", "git@github.com:Alice/.github"
        )

        named = [(entry["account"], entry["repository"]) for entry in self._entries()]
        self.assertEqual(named, [("Alice", "My.Tool"), ("Alice", ".github")])

    def test_a_refused_address_changes_nothing(self) -> None:
        self._serve("https", "alice/good")
        self.config.write_text("# mine\nrepositories: []\n", encoding="utf-8")
        before = self.config.read_bytes()

        for command, address in product((("config", "add"), ("clone",)), REFUSED):
            with self.subTest(command=command, address=address):
                self.assertEqual(self._run(*command, address)[0], 2)
                self.assertEqual(self._run(*command, GOOD, address)[0], 2)

                self.assertEqual(self.config.read_bytes(), before)
                self.assertFalse(self.base.exists())
        self.assertEqual(self._add(GOOD, "typo")[0], 2)
        self.assertEqual(self.config.read_bytes(), before)

    def test_the_output_repeats_no_foreign_text(self) -> None:
        commands = (("config", "add"), ("clone",), ("install",), ("create",))
        told = {
            (command, address): self._run(*command, address)
            for command, address in product(commands, REFUSED)
        }
        steering = self.home / "old\x1b[2J"
        steering.mkdir()
        self._folder("token", f"https://alice:{TOKEN}@github.com/alice/mytool")
        self._folder("escape", "https://github.com/alice/mytool\x1b[2J")
        told[("config", "add"), "folders"] = self._add(*self.home.iterdir())

        for typed, (code, out, err) in told.items():
            with self.subTest(typed=typed):
                self.assertNotEqual(code, 0)
                self.assertNotIn(TOKEN, out + err)
                self.assertNotIn("\x1b", out + err)
        self.assertEqual(self._entries(), [])

    def test_a_place_that_takes_no_address_repeats_no_foreign_text(self) -> None:
        spellings = (
            *REFUSED,
            f"alice:{TOKEN}@github.com/alice/mytool",
            f"https://alice:my {TOKEN}@github.com/alice/mytool",
            f"https://alice:my?{TOKEN}@github.com/alice/mytool",
        )
        places = ((), ("config",), ("gc",), ("clone", "--clone-mode"))
        places += (("pull", "--jobs"),)
        lines = [(*place, address) for place, address in product(places, spellings)]
        lines += [("config", "add", f"--url={address}") for address in spellings]

        for line in lines:
            with self.subTest(line=line):
                code, out, err = self._run(*line)

                self.assertEqual(code, 2)
                self.assertNotIn(TOKEN, out + err)
                self.assertNotIn("\x1b", out + err)
        self.assertIn("'nonsense'", self._run("nonsense")[2])

    def test_other_commands_repeat_no_foreign_text(self) -> None:
        address = f"https://alice:{TOKEN}@github.com/alice/mytool"
        self._serve("https", "alice/good")
        self.assertEqual(self._run("clone", GOOD)[0], 0)
        lines = [
            (*place, typed)
            for typed in (address, address.split("://")[1])
            for place in (
                ("workspace", "check"),
                ("workspace", "locate", "--folder"),
                ("worktree", "flow"),
                ("code-scanning", "--repo"),
                ("actions", "pending", "--repos"),
                ("actions", "pending", "--owner"),
                ("credentials", "github-readonly", "gh"),
                ("credentials", "github-readonly", "gh", "api"),
            )
        ]
        lines += [("pull", "good", "-a", address, "main")]
        lines += [("show", "good", "--preview", "-a", address)]
        keyed = f"https://github.com/a/b?private_token={TOKEN}"
        lines += [("worktree", "flow", keyed.split("://")[1])]
        lines += [("code-scanning", "--repo", f"b?private_token={TOKEN}")]
        lines += [("pull", "good", *preview, "-a", keyed) for preview in PREVIEWS]

        with patch.dict(os.environ, {"GH_CONFIG_DIR": str(self.root / "gh")}):
            for line in lines:
                with self.subTest(line=line):
                    code, out, err = self._run(*line)

                    self.assertEqual(code == 0, "--preview" in line)
                    self.assertNotIn(TOKEN, out + err)

    def test_a_token_in_the_config_is_not_shown(self) -> None:
        entry = {**dict(zip(NAMES, ("github.com", "alice", "mytool")))}
        entry["replacement"] = f"alice:{TOKEN}@github.com/alice/mytool"
        self.config.write_text(yaml.safe_dump({"repositories": [entry]}), "utf-8")

        for preview, code in (((), 1), (("--preview",), 0)):
            with self.subTest(preview=preview):
                told = self._run("clone", "mytool", "--clone-mode", "https", *preview)

                self.assertEqual(told[0], code)
                self.assertNotIn(TOKEN, told[1] + told[2])

    def test_no_flag_writes_a_token(self) -> None:
        address = f"https://alice:{TOKEN}@github.com/alice/mytool"
        named = [f"--{n}={v}" for n, v in zip(NAMES, ("github.com", "alice", "m"))]
        bare = address.split("://")[1]
        keyed = f"gitlab.com/a/b?private_token={TOKEN}"

        for flag, value in (
            *product(("replacement", "alias"), (address, bare, keyed, f"b;{TOKEN}")),
            *product(("command", "description"), (f"https://{keyed}", bare)),
            ("description", f"https://alice:x/{TOKEN}@github.com/alice/mytool"),
            ("command", address),
            ("description", f"see {address}"),
        ):
            with self.subTest(flag=flag, value=value):
                code, out, err = self._run("config", "add", *named, f"--{flag}", value)

                self.assertEqual((code, self.config.exists()), (2, False))
                self.assertNotIn(TOKEN, out + err)
        described = "by a@b.example, see https://b.example/@a?page=2#top"
        kept = ("--replacement", "mirror.example/a/b", "--description", described)
        self.assertEqual(self._run("config", "add", *named, *kept)[0], 0)

    def test_an_address_behind_a_flag_is_refused(self) -> None:
        names = ("--provider", "--account", "--repository")
        good = dict(zip(names, ("github.com", "alice", "mytool")))
        address = f"https://alice:{TOKEN}@github.com/alice/mytool"
        typed = (address, address.split("://")[1], f"b?key={TOKEN}", f"b;{TOKEN}")

        for name, value in product(names, typed):
            with self.subTest(name=name, value=value):
                flags = {**good, name: value}

                code, out, err = self._run(
                    "config", "add", *(word for pair in flags.items() for word in pair)
                )

                self.assertEqual((code, self.config.exists()), (2, False))
                self.assertNotIn(TOKEN, out + err)
                self.assertIn("pkgmgr config add ADDRESS", err)

    def test_the_output_says_what_all_does_now(self) -> None:
        self._serve("https", "alice/good")
        for command in (("config", "add"), ("clone",)):
            with self.subTest(command=command):
                self.config.unlink(missing_ok=True)

                code, out, _ = self._run(*command, GOOD)

                self.assertEqual(code, 0)
                self.assertIn("pkgmgr install --all", out)
                self.assertIn("pkgmgr config ignore NAME --set true", out)
                self.assertNotIn("--all", self._run(*command, GOOD)[1])

    def test_a_preview_adds_nothing(self) -> None:
        folder = self._folder("old/one", "git@github.com:alice/one.git")
        before = sorted(os.listdir(self.config.parent))

        code, out, _ = self._add("--preview", GOOD, folder)

        self.assertEqual(code, 0)
        for text in ("good", "clone_mode: https", "one", f"directory: {folder}"):
            self.assertIn(text, out)
        code, out, _ = self._run("clone", "--preview", GOOD)
        self.assertEqual(code, 0)
        self.assertIn(f"{GOOD}.git", out)
        self.assertEqual(sorted(os.listdir(self.config.parent)), before)
        self.assertFalse(self.base.exists())


if __name__ == "__main__":
    unittest.main()
