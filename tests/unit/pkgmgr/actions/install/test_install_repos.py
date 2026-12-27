import os
import tempfile
import unittest
from typing import Any
from unittest.mock import MagicMock, patch

from pkgmgr.actions.install import install_repos
from tests.support.cli import CheckoutCase
from tests.support.programs import give_away, needs_programs

Repository = dict[str, Any]


class TestInstallReposOrchestration(unittest.TestCase):
    def setUp(self) -> None:
        self.base_dir = "/fake/base"
        self.bin_dir = "/fake/bin"

        self.repo1: Repository = {
            "account": "kevinveenbirkenbach",
            "repository": "repo-one",
            "alias": "repo-one",
            "verified": {"gpg_keys": ["FAKEKEY"]},
        }
        self.repo2: Repository = {
            "account": "kevinveenbirkenbach",
            "repository": "repo-two",
            "alias": "repo-two",
            "verified": {"gpg_keys": ["FAKEKEY"]},
        }
        self.all_repos: list[Repository] = [self.repo1, self.repo2]

    @patch("pkgmgr.actions.install.InstallationPipeline")
    @patch("pkgmgr.actions.install.clone_repos")
    @patch("pkgmgr.actions.install.resolve_repo_dir")
    @patch("pkgmgr.actions.install.os.path.exists", return_value=True)
    @patch("pkgmgr.actions.install.checkout_errors", return_value=[])
    def test_install_repos_runs_pipeline_for_each_repo(
        self,
        _mock_checkout_errors: MagicMock,
        _mock_exists: MagicMock,
        mock_get_repo_dir: MagicMock,
        mock_clone_repos: MagicMock,
        mock_pipeline_cls: MagicMock,
    ) -> None:
        """
        install_repos() should construct a RepoContext for each repository and
        run the InstallationPipeline exactly once per selected repo when the
        repo directory exists and verification passes.
        """
        mock_get_repo_dir.side_effect = [
            os.path.join(self.base_dir, "repo-one"),
            os.path.join(self.base_dir, "repo-two"),
        ]

        selected = [self.repo1, self.repo2]

        install_repos(
            selected_repos=selected,
            repositories_base_dir=self.base_dir,
            bin_dir=self.bin_dir,
            all_repos=self.all_repos,
            no_verification=False,
            preview=False,
            quiet=False,
            clone_mode="ssh",
            update_dependencies=False,
        )

        # clone_repos must not be called because directories "exist"
        mock_clone_repos.assert_not_called()

        # A pipeline is constructed once, then run() is invoked once per repo
        self.assertEqual(mock_pipeline_cls.call_count, 1)
        pipeline_instance = mock_pipeline_cls.return_value
        self.assertEqual(pipeline_instance.run.call_count, len(selected))

    def _install_unverified(self, answer: MagicMock, silent: bool) -> MagicMock:
        """
        Args:
            answer: takes the place of input().
            silent: the --silent option.

        Returns:
            The pipeline's run() after the installation of a repository whose
            verification fails.
        """
        failed = ["invalid signature"]
        with (
            tempfile.TemporaryDirectory() as checkout,
            patch("pkgmgr.actions.install.checkout_errors", return_value=failed),
            patch("pkgmgr.actions.install.InstallationPipeline.run") as run,
            patch("builtins.input", answer),
        ):
            repo = {**self.repo1, "directory": checkout}
            try:
                install_repos(
                    selected_repos=[repo],
                    repositories_base_dir=self.base_dir,
                    bin_dir=self.bin_dir,
                    all_repos=[repo],
                    no_verification=False,
                    preview=False,
                    quiet=False,
                    clone_mode="ssh",
                    update_dependencies=False,
                    silent=silent,
                )
            except SystemExit as exc:
                self.assertEqual(exc.code, 1)
                self.assertFalse(silent)
            else:
                self.assertTrue(silent)
        return run

    def test_a_declined_repository_is_not_installed_and_fails(self) -> None:
        answer = MagicMock(return_value="n")

        self._install_unverified(answer, silent=False).assert_not_called()

        answer.assert_called_once()

    def test_silent_skips_an_unverified_repository_without_asking(self) -> None:
        answer = MagicMock(return_value="y")

        self._install_unverified(answer, silent=True).assert_not_called()

        answer.assert_not_called()


@needs_programs("make")
class FolderOfAnotherUserTests(CheckoutCase):
    def setUp(self) -> None:
        super().setUp()
        with open(os.path.join(self.checkout, "Makefile"), "w") as fh:
            fh.write(f"install:\n\ttouch '{self.root}/ran'\n")

    def test_the_users_own_folder_is_installed(self) -> None:
        self._run("install", "demo")

        self.assertTrue(os.path.exists(os.path.join(self.root, "ran")))

    def test_a_folder_of_another_user_is_named_and_not_installed(self) -> None:
        give_away(self, self.checkout)

        code, _, err = self._run("install", "demo", "--no-verification")

        self.assertFalse(os.path.exists(os.path.join(self.root, "ran")))
        self.assertEqual(code, 1)
        self.assertIn(f"'{self.checkout}' belongs to", err)


if __name__ == "__main__":
    unittest.main()
