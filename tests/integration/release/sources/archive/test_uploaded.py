from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from tests.integration.release._case import git
from tests.integration.release.sources.archive._case import FORMED, MOVED, ArchiveCase


class UploadedTests(ArchiveCase):
    def setUp(self) -> None:
        super().setUp()
        self.released_before(8)
        self.taken: list[tuple[str, str, list[str]]] = []
        upload = patch("pkgmgr.actions.publish.workflow._upload", self._take)
        upload.start()
        self.addCleanup(upload.stop)

    def _take(self, _target: object, tag: str, source: str, *_rest: object) -> None:
        moved = Path(source, "docs", "changelog").glob("000.*.md")
        commit = git(source, "rev-parse", "HEAD")
        self.taken.append((tag, commit, sorted(path.name for path in moved)))

    def test_the_package_holds_the_archive_of_its_tag(self) -> None:
        code, out = self.pkgmgr("release", "patch", "-m", FORMED, "--prepare")
        self.assertEqual(code, 0, out)
        self.commit()
        merged = self.merge()
        git(self.repo, "switch", "-q", "feat")
        git(self.repo, "rm", "-q", *(f"docs/changelog/{name}" for name in MOVED))
        self.commit()
        self.merge()

        tree = git(self.canonical, "rev-parse", f"{merged}^{{tree}}")
        code, out = self.finish("--expect-tree", tree)

        self.assertEqual((code, self.files()), (0, []), out)
        self.assertEqual(self.taken, [("v0.8.1", merged, MOVED)])
