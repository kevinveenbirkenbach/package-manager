from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pkgmgr.actions.repository.create import service as service_mod
from pkgmgr.actions.repository.create.git_bootstrap import GitBootstrapper
from pkgmgr.actions.repository.create.mirrors import MirrorBootstrapper
from pkgmgr.actions.repository.create.templates import TemplateRenderer
from tests.support.programs import give_away


class TestCreateTargetGuard(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.repos_base = self.tmp / "Repositories"
        self.user_cfg = self.tmp / "user.yml"
        self.target = self.repos_base / "github.com" / "acme" / "repo"

        tpl_dir = self.tmp / "tpl"
        tpl_dir.mkdir()
        (tpl_dir / "README.md.j2").write_text("# {{ repository }}\n", encoding="utf-8")

        patches = [
            patch.object(
                TemplateRenderer, "_resolve_templates_dir", return_value=str(tpl_dir)
            ),
            patch.object(GitBootstrapper, "init_repo", return_value=True),
            patch.object(MirrorBootstrapper, "write_defaults"),
            patch.object(MirrorBootstrapper, "setup"),
            patch.object(service_mod, "get_config_value", return_value=None),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self._tmp.cleanup)

    def _run(
        self,
        identifier: str,
        repositories: list | None = None,
        remote: bool = False,
    ) -> None:
        config = {
            "directories": {"repositories": str(self.repos_base)},
            "repositories": repositories or [],
        }
        service_mod.CreateRepoService(
            config_merged=config,
            user_config_path=str(self.user_cfg),
            bin_dir=str(self.tmp / "bin"),
        ).run(identifier=identifier, preview=False, remote=remote)

    def _seed_existing_checkout(self) -> Path:
        self.target.mkdir(parents=True)
        readme = self.target / "README.md"
        readme.write_text("uncommitted work\n", encoding="utf-8")
        return readme

    def test_existing_non_empty_target_is_refused_and_untouched(self) -> None:
        readme = self._seed_existing_checkout()

        with self.assertRaises(SystemExit) as ctx:
            self._run("github.com/acme/repo")

        self.assertIn(str(self.target), str(ctx.exception.code))
        self.assertEqual(readme.read_text(encoding="utf-8"), "uncommitted work\n")
        self.assertFalse(self.user_cfg.exists())

    def test_missing_target_is_created(self) -> None:
        self._run("github.com/acme/repo")

        self.assertEqual(
            (self.target / "README.md").read_text(encoding="utf-8"), "# repo\n"
        )

    def test_empty_target_is_used(self) -> None:
        self.target.mkdir(parents=True)

        self._run("github.com/acme/repo")

        self.assertEqual(
            (self.target / "README.md").read_text(encoding="utf-8"), "# repo\n"
        )

    def test_a_target_removed_during_the_check_counts_as_absent(self) -> None:
        self.target.mkdir(parents=True)

        with patch.object(service_mod.os, "listdir", side_effect=FileNotFoundError):
            self._run("github.com/acme/repo")

        self.assertEqual(
            (self.target / "README.md").read_text(encoding="utf-8"), "# repo\n"
        )

    def test_port_identifier_refused_on_checkout_sharing_its_path(self) -> None:
        readme = self._seed_existing_checkout()

        with self.assertRaises(SystemExit):
            self._run("github.com:2222/acme/repo")

        self.assertEqual(readme.read_text(encoding="utf-8"), "uncommitted work\n")

    def test_a_port_identifier_without_a_config_entry_is_refused_before_any_write(
        self,
    ) -> None:
        with self.assertRaises(SystemExit) as ctx:
            self._run("github.com:2222/acme/repo")

        self.assertIn("github.com:2222/acme/repo", str(ctx.exception.code))
        self.assertFalse(self.user_cfg.exists())
        self.assertFalse(self.repos_base.exists())

    def test_port_differing_from_configured_entry_is_refused(self) -> None:
        configured = {"provider": "github.com", "account": "acme", "repository": "repo"}

        with self.assertRaises(SystemExit) as ctx:
            self._run("github.com:2222/acme/repo", repositories=[configured])

        self.assertIn("2222", str(ctx.exception.code))
        self.assertFalse(self.target.exists())

    def test_url_port_matches_configured_shorthand_with_leading_zero(self) -> None:
        configured = {
            "provider": "git.example.org",
            "account": "acme",
            "repository": "repo",
            "port": "02222",
        }

        self._run("ssh://git@git.example.org:2222/acme/repo.git", [configured])

        self.assertTrue(
            (
                self.repos_base / "git.example.org" / "acme" / "repo" / "README.md"
            ).exists()
        )

    def test_render_never_overwrites_an_existing_file(self) -> None:
        readme = self._seed_existing_checkout()

        with self.assertRaises(FileExistsError):
            TemplateRenderer().render(
                repo_dir=str(self.target),
                context={"repository": "repo"},
                preview=False,
                resume=False,
            )

        self.assertEqual(readme.read_text(encoding="utf-8"), "uncommitted work\n")

    def test_a_template_output_appearing_after_the_check_is_an_identifier_refusal(
        self,
    ) -> None:
        readme = self._seed_existing_checkout()

        with (
            patch.object(service_mod, "_resume", return_value=False),
            self.assertRaises(SystemExit) as ctx,
        ):
            self._run("github.com/acme/repo")

        self.assertIn("README.md", str(ctx.exception.code))
        self.assertEqual(readme.read_text(encoding="utf-8"), "uncommitted work\n")
        with self.assertRaises(SystemExit):
            self._run("github.com/acme/repo")

    def test_an_interrupted_create_resumes_and_finishes(self) -> None:
        with (
            patch.object(MirrorBootstrapper, "setup", side_effect=RuntimeError),
            self.assertRaises(RuntimeError),
        ):
            self._run("github.com/acme/repo")
        readme = self.target / "README.md"
        readme.write_text("edited after the interruption\n", encoding="utf-8")

        with patch.object(
            GitBootstrapper, "push_default_branch", return_value=True
        ) as push:
            self._run("github.com/acme/repo", remote=True)

        push.assert_called_once()
        self.assertEqual(
            readme.read_text(encoding="utf-8"), "edited after the interruption\n"
        )
        with self.assertRaises(SystemExit):
            self._run("github.com/acme/repo")

    def test_a_failed_push_leaves_the_create_resumable(self) -> None:
        with patch.object(GitBootstrapper, "push_default_branch", return_value=False):
            self._run("github.com/acme/repo", remote=True)

        with patch.object(
            GitBootstrapper, "push_default_branch", return_value=True
        ) as push:
            self._run("github.com/acme/repo", remote=True)

        push.assert_called_once()

    def test_a_refused_mirror_set_up_skips_the_push_and_stays_resumable(self) -> None:
        with patch.object(
            GitBootstrapper, "push_default_branch", return_value=True
        ) as push:
            with patch.object(MirrorBootstrapper, "setup", return_value=False):
                self._run("github.com/acme/repo", remote=True)
            push.assert_not_called()

            self._run("github.com/acme/repo", remote=True)

        push.assert_called_once()

    def test_a_folder_of_another_user_is_refused_and_untouched(self) -> None:
        for name in ("empty", "begun"):
            with self.subTest(name=name):
                target = self.target.with_name(name)
                target.mkdir(parents=True)
                if name == "begun":
                    (target / ".pkgmgr-create").touch()
                before = sorted(target.iterdir())
                give_away(self, target)

                with self.assertRaises(SystemExit) as ctx:
                    self._run(f"github.com/acme/{name}")

                self.assertIn(f"'{target}' belongs to", str(ctx.exception.code))
                self.assertEqual(sorted(target.iterdir()), before)
                self.assertFalse(self.user_cfg.exists())

    def test_a_commit_leaving_staged_changes_skips_the_push_and_stays_resumable(
        self,
    ) -> None:
        with (
            patch.object(GitBootstrapper, "init_repo", return_value=False),
            patch.object(GitBootstrapper, "push_default_branch") as skipped,
        ):
            self._run("github.com/acme/repo", remote=True)

        with patch.object(
            GitBootstrapper, "push_default_branch", return_value=True
        ) as push:
            self._run("github.com/acme/repo", remote=True)

        skipped.assert_not_called()
        push.assert_called_once()


if __name__ == "__main__":
    unittest.main()
