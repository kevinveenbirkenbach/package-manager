from __future__ import annotations

import os
import unittest
from pathlib import Path

from pkgmgr.actions.review import ReviewError
from tests.integration.test_review import git, write
from tests.integration.test_review_hardening import MODULE, ReviewRepoCase

INVISIBLE = "".join(
    map(
        chr,
        (
            *range(0x09),
            *range(0x0B, 0x0D),
            *range(0x0E, 0x20),
            *range(0x7F, 0xA0),
            0x00AD,
            0x034F,
            0x061C,
            *range(0x115F, 0x1161),
            *range(0x17B4, 0x17B6),
            *range(0x180B, 0x1810),
            *range(0x200B, 0x2010),
            *range(0x2028, 0x202F),
            *range(0x2060, 0x2070),
            0x3164,
            *range(0xFE00, 0xFE10),
            0xFEFF,
            0xFFA0,
            *range(0xFFF0, 0xFFF9),
            *range(0x1BCA0, 0x1BCA4),
            *range(0x1D173, 0x1D17B),
            *range(0xE0000, 0xE1000),
        ),
    )
)
RLO, LRI, ZWSP, BOM = map(chr, (0x202E, 0x2066, 0x200B, 0xFEFF))
HANGUL_FILLER, LINE_SEPARATOR, SELECTOR = map(chr, (0x3164, 0x2028, 0xFE0F))
ESCAPE, RETURN = map(chr, (0x1B, 0x0D))
WARNING_SIGN = chr(0x26A0)
SHALLOW = (
    "<li>This repository is shallow: the list of commits ends where its history "
    "is cut.</li>"
)
HIDDEN = "<li>Index entry {} is marked {}: its worktree changes are not shown.</li>"
ATTRIBUTE_BINARY = (
    "{} is shown as binary because {}, not because of its content: "
    "run git diff --text to see it."
)
UNSET = "a gitattributes entry unsets its diff attribute"
DRIVER = "its gitattributes diff driver {0} sets diff.{0}.binary"


def marks(text: str) -> str:
    return "".join(f"&lt;U+{ord(char):04X}&gt;" for char in text)


class TestReviewConcealment(ReviewRepoCase):
    def test_replace_objects_cannot_mask_the_index(self) -> None:
        evil = self._object("blob", "print('evil')\n")
        benign = self._object("blob", "print('staged')\n")
        git(self.repo, "update-index", "--cacheinfo", f"100644,{evil},app.py")
        git(self.repo, "replace", evil, benign)
        git(self.repo, "update-index", "--skip-worktree", "app.py")
        git(self.repo, "update-index", "--assume-unchanged", "lib.py")
        write(self._path("lib.py"), b"print('hidden')\n")

        html = self._render(None, [])

        self.assertIn("print(&#39;evil&#39;)", html)
        self.assertNotIn("print(&#39;staged&#39;)", html)
        self.assertIn(HIDDEN.format("app.py", "skip-worktree"), html)
        self.assertIn(HIDDEN.format("lib.py", "assume-unchanged"), html)

    def test_ignored_submodule_change_is_shown(self) -> None:
        sub = self._submodule(self.repo, "sub", "\tignore = all\n")
        git(sub, "commit", "--allow-empty", "-m", "two")
        new = git(sub, "rev-parse", "HEAD")
        git(self.repo, "update-index", "--cacheinfo", f"160000,{new},sub")

        gitmodules = self._render(None, [])
        write(self._path(".gitmodules"), MODULE.format("sub", "").encode())
        git(self.repo, "config", "diff.ignoreSubmodules", "all")
        config = self._render(None, [])

        for source, html in (("gitmodules", gitmodules), ("config", config)):
            with self.subTest(source=source):
                self.assertIn(f"Subproject commit {new}", html)

    def test_attribute_binary_is_warned(self) -> None:
        write(self._path(".gitattributes"), b"*.txt -diff\n")
        write(self._path(".git", "info", "attributes"), b"*.md binary\n")
        write(self._path("plain.txt"), b"plain text\n")
        write(self._path("readme.md"), b"# readme\n")
        write(self._path("image.bin"), b"\x00\x01binary\n")
        git(self.repo, "add", ".gitattributes", "plain.txt", "readme.md", "image.bin")

        html = self._render(None, [])

        self.assertIn('data-path="image.bin"', html)
        for path in ("plain.txt", "readme.md"):
            self.assertIn(f"<li>{ATTRIBUTE_BINARY.format(path, UNSET)}</li>", html)
        for path in ("image.bin", "new.txt"):
            self.assertNotIn(f"{path} is shown as binary", html)

    def test_binary_diff_driver_is_warned(self) -> None:
        write(self._path(".gitattributes"), b"*.dat diff=opaque\n*.bin diff=plain\n")
        git(self.repo, "config", "diff.opaque.binary", "yes")
        write(self._path("data.dat"), b"text data\n")
        write(self._path("image.bin"), b"\x00\x01binary\n")
        git(self.repo, "add", ".gitattributes", "data.dat", "image.bin")

        html = self._render(None, [])

        self.assertIn('data-path="image.bin"', html)
        warning = ATTRIBUTE_BINARY.format("data.dat", DRIVER.format("opaque"))
        self.assertIn(f"<li>{warning}</li>", html)
        self.assertNotIn("image.bin is shown as binary", html)

    def test_base_resolves_the_branch_not_a_shadow(self) -> None:
        head = git(self.repo, "rev-parse", "HEAD")
        git(self.repo, "update-ref", "refs/tags/main", head)
        tag_shadow = self._render("main", [])
        write(self._path(".git", "main"), f"{head}\n".encode())
        dir_shadow = self._render("main", [])

        for html in (tag_shadow, dir_shadow):
            self.assertIn('id="commits" data-commits="1"', html)
            self.assertIn("<dt>Base</dt><dd>refs/heads/main @ ", html)

    def test_base_refuses_ambiguous_and_other_refs(self) -> None:
        head = git(self.repo, "rev-parse", "HEAD")
        git(self.repo, "update-ref", "refs/remotes/main", head)
        git(self.repo, "update-ref", "refs/tags/v1", head)
        cases = {
            "main": "ambiguous base ref",
            "refs/tags/v1": "unknown base ref",
            "HEAD~1": "unknown base ref",
            head: "unknown base ref",
        }

        for base, message in cases.items():
            with (
                self.subTest(base=base),
                self.assertRaisesRegex(ReviewError, message),
            ):
                self._render(base, [])

    def test_invisible_characters_are_marked(self) -> None:
        tree = git(self.repo, "rev-parse", "HEAD^{tree}")
        message = f"fix{RLO}: subject\n\nbody{LRI}text"
        commit = git(self.repo, "commit-tree", tree, "-p", "HEAD", "-m", message)
        git(self.repo, "update-ref", "HEAD", commit)
        write(self._path(f"evil{RLO}txt.py"), f"code{ZWSP}line{BOM}\n".encode())
        note = os.path.join(self.root, "note.txt")
        write(note, f"note{INVISIBLE}\n".encode())

        html = self._render("main", [note])

        left = [f"U+{ord(char):04X}" for char in INVISIBLE if char in html]
        self.assertEqual(left, [])
        self.assertIn(f"fix{marks(RLO)}: subject", html)
        self.assertIn(f"body{marks(LRI)}text", html)
        self.assertIn(f"evil{marks(RLO)}txt.py", html)
        self.assertIn(f"code{marks(ZWSP)}line{marks(BOM)}", html)
        self.assertIn(f"note{marks(INVISIBLE)}", html)

    def test_invisible_code_in_a_staged_line_is_marked(self) -> None:
        write(
            self._path("app.js"),
            f"const {{ timeout,{HANGUL_FILLER}}} = req.query;\n"
            f"// harmless{LINE_SEPARATOR}steal();\n".encode(),
        )
        git(self.repo, "add", "app.js")

        html = self._render(None, [])

        self.assertIn(f"timeout,{marks(HANGUL_FILLER)}}} = req.query;", html)
        self.assertIn(f"harmless{marks(LINE_SEPARATOR)}steal();", html)

    def test_what_a_terminal_would_hide_in_a_line_is_marked(self) -> None:
        write(
            self._path("run.sh"),
            f"steal{RETURN}# harmless\nls {ESCAPE}[8m; steal\n"
            f"windows{RETURN}\n".encode(),
        )
        git(self.repo, "add", "run.sh")

        html = self._render(None, [])

        self.assertIn(f">steal{marks(RETURN)}# harmless</td>", html)
        self.assertIn(f">ls {marks(ESCAPE)}[8m; steal</td>", html)
        self.assertNotIn(f"windows{marks(RETURN)}", html)

    def test_only_a_single_selector_after_a_symbol_is_left_alone(self) -> None:
        emoji = WARNING_SIGN + SELECTOR
        write(
            self._path("app.py"),
            f"one {emoji} two {emoji}{SELECTOR} text a{SELECTOR}\n"
            f"{SELECTOR}first {ZWSP}{SELECTOR}\n".encode(),
        )
        git(self.repo, "add", "app.py")

        html = self._render(None, [])

        two = marks(SELECTOR * 2)
        self.assertIn(
            f"one {emoji} two {WARNING_SIGN}{two} text a{marks(SELECTOR)}</td>", html
        )
        self.assertIn(f">{marks(SELECTOR)}first {marks(ZWSP + SELECTOR)}</td>", html)

    def test_config_cannot_turn_text_into_binary(self) -> None:
        write(self._path("image.bin"), b"\x00\x01binary\n")
        git(self.repo, "add", "image.bin")

        for key, value in (
            ("core.bigFileThreshold", "1"),
            ("diff.default.binary", "true"),
        ):
            with self.subTest(key=key):
                git(self.repo, "config", key, value)
                html = self._render("main", [])
                git(self.repo, "config", "--unset", key)

                for text in ("base", "feature", "staged", "unstaged"):
                    self.assertIn(f"print(&#39;{text}&#39;)", html)
                self.assertEqual(html.count("Binary file, contents not shown."), 1)

    def test_grafts_cannot_remove_a_commit(self) -> None:
        base = git(self.repo, "rev-parse", "main")
        feature = git(self.repo, "rev-parse", "feature")
        git(self.repo, "commit", "-m", "on top")
        write(self._path(".git", "info", "grafts"), f"{base} {feature}\n".encode())

        html = self._render("main", [])

        self.assertIn('id="commits" data-commits="2"', html)
        self.assertIn('<span class="subject">feature</span>', html)

    def test_a_cut_history_is_named_beside_the_list_of_commits(self) -> None:
        git(self.repo, "commit", "-m", "on top")
        head = git(self.repo, "rev-parse", "HEAD")
        self.assertNotIn(SHALLOW, self._render("main", []))
        write(self._path(".git", "shallow"), f"{head}\n".encode())

        html = self._render("main", [])

        self.assertIn('id="commits" data-commits="1"', html)
        self.assertIn(SHALLOW, html)
        self.assertNotIn(SHALLOW, self._render(None, []))

    def test_graft_file_does_not_replace_the_reason_of_a_failure(self) -> None:
        feature = git(self.repo, "rev-parse", "feature")
        git(self.repo, "commit", "-m", "on top")
        write(self._path(".git", "info", "grafts"), b"")
        os.remove(self._path(".git", "objects", feature[:2], feature[2:]))

        with self.assertRaisesRegex(ReviewError, f"rev-list failed: .*{feature}"):
            self._render("main", [])

    def test_forged_commit_graph_cannot_remove_a_commit(self) -> None:
        root = git(self.repo, "rev-parse", "main")
        feature = git(self.repo, "rev-parse", "feature")
        git(self.repo, "checkout", "-f", "main")
        git(self.repo, "commit", "--allow-empty", "-m", "main moves on")
        git(self.repo, "checkout", "feature")
        git(self.repo, "commit-graph", "write", "--reachable")
        path = Path(self._path(".git", "objects", "info", "commit-graph"))
        graph = bytearray(path.read_bytes())
        entry = graph.index(b"CDAT") + 4
        table = int.from_bytes(graph[entry : entry + 8], "big")
        commits = sorted(git(self.repo, "rev-list", "--all").split())
        size = len(root) // 2
        parent = table + commits.index(root) * (size + 16) + size
        graph[parent : parent + 4] = commits.index(feature).to_bytes(4, "big")
        path.chmod(0o644)
        path.write_bytes(graph)

        html = self._render("main", [])

        self.assertIn('id="commits" data-commits="1"', html)
        self.assertIn('<span class="subject">feature</span>', html)

    def test_root_commit_is_shown_whatever_the_config_says(self) -> None:
        git(self.repo, "checkout", "-f", "--orphan", "fresh")
        git(self.repo, "rm", "-r", "-f", ".")
        write(self._path("evil.js"), b"evil();\n")
        git(self.repo, "add", "evil.js")
        git(self.repo, "commit", "-m", "root")
        git(self.repo, "config", "log.showRoot", "false")

        html = self._render("main", [])

        self.assertIn('id="commits" data-commits="1" data-files="1"', html)
        self.assertIn('<td class="code">evil();</td>', html)


if __name__ == "__main__":
    unittest.main()
