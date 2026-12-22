from __future__ import annotations

import argparse
import os
import sys
from dataclasses import dataclass
from typing import Any

from pkgmgr.actions.proxy import exec_proxy_command
from pkgmgr.actions.repository.clone import clone_repos
from pkgmgr.actions.repository.pull import pull_with_verification
from pkgmgr.actions.repository.push import push_in_parallel, push_repo_dirs
from pkgmgr.cli.context import CLIContext
from pkgmgr.cli.errors import fail, fail_without_selection
from pkgmgr.cli.helptext import ExamplesHelpFormatter, examples
from pkgmgr.core.git import run
from pkgmgr.core.git.errors import GitBaseError
from pkgmgr.core.repository.dir import get_repo_dir
from pkgmgr.core.repository.selected import get_selected_repos

PROXY_COMMANDS: dict[str, list[str]] = {
    "git": [
        "pull",
        "push",
        "diff",
        "add",
        "show",
        "checkout",
        "clone",
        "reset",
        "revert",
        "rebase",
        "status",
        "commit",
    ],
    "docker": [
        "start",
        "stop",
        "build",
    ],
    "docker compose": [
        "up",
        "down",
        "exec",
        "ps",
        "restart",
    ],
}


OWN_ARGUMENT_HANDLING = frozenset({"clone", "pull", "push"})
RUNS_IN_EACH = (
    "Run `{tool}` in the directory of each selected repository. A "
    "repository whose directory is missing is skipped."
)
MORE_THAN_THE_TOOL = frozenset({"clone", "push"})
TOOL_HELP = "See `{tool} --help` for the arguments that -a passes on."
ARGS_QUOTING = (
    "Everything after -a is joined with spaces and run through the shell, "
    "so an argument that holds a space needs its own quotes."
)


@dataclass(frozen=True)
class ProxyHelp:
    """
    Attributes:
        summary: the line `pkgmgr --help` prints for the command.
        commands: example command lines for the epilog.
        details: what the command does beyond running the tool, if
            anything.
    """

    summary: str
    commands: tuple[str, ...]
    details: str = ""


PROXY_HELP: dict[str, ProxyHelp] = {
    "pull": ProxyHelp(
        summary=(
            "Run `git pull` in each selected repository, after the "
            "`verified` check of its config entry; --preview prints the "
            "command."
        ),
        details=(
            "A config entry can name a `verified` commit or GPG keys. When "
            "the remote head or the signing key of the newest commit does "
            "not match, pkgmgr asks before it pulls; --no-verification "
            "and --preview skip the question. A failed pull does not stop "
            "the others; pkgmgr then exits 1."
        ),
        commands=(
            "pkgmgr pull",
            "pkgmgr pull --all",
            "pkgmgr pull --all -a --rebase",
        ),
    ),
    "push": ProxyHelp(
        summary=(
            "Sign the newest commit if needed and push the current branch "
            "to every push URL of origin; --preview prints the steps."
        ),
        details=(
            "Without an identifier pkgmgr pushes the working copy that "
            "holds the current directory, also when it is not in the "
            "config. An unsigned newest commit that is not pushed yet is "
            "replaced by a signed copy, which changes its hash; --no-sign "
            "pushes it as it is. Every push uses --force-with-lease, and "
            "pkgmgr refuses to drop commits a remote already has unless "
            "--rewrite is given."
        ),
        commands=(
            "pkgmgr push --preview",
            "pkgmgr push",
            "pkgmgr push --all -j 1",
        ),
    ),
    "clone": ProxyHelp(
        summary=(
            "Clone each selected repository from the URL in the config "
            "into the repositories directory; skips one that exists."
        ),
        details=(
            "The target is "
            "<repositories>/<provider>/<account>/<repository>. This is "
            "not `git clone URL`: the URL comes from the config entry. -a "
            "has no effect here."
        ),
        commands=(
            "pkgmgr clone mytool",
            "pkgmgr clone --all --clone-mode https",
            "pkgmgr clone --all --preview",
        ),
    ),
    "status": ProxyHelp(
        summary=("Run `git status` in each selected repository. Reads only."),
        commands=(
            "pkgmgr status",
            "pkgmgr status --all",
            "pkgmgr status --all -a --short",
        ),
    ),
    "diff": ProxyHelp(
        summary=("Run `git diff` in each selected repository. Reads only."),
        commands=(
            "pkgmgr diff",
            "pkgmgr diff --all -a --stat",
        ),
    ),
    "show": ProxyHelp(
        summary=("Run `git show` in each selected repository. Reads only."),
        commands=(
            "pkgmgr show",
            "pkgmgr show mytool -a --stat HEAD~1",
        ),
    ),
    "add": ProxyHelp(
        summary=(
            "Run `git add` in each selected repository; stages the files "
            "named after -a."
        ),
        commands=(
            "pkgmgr add -a .",
            "pkgmgr add --all --preview -a README.md",
        ),
    ),
    "commit": ProxyHelp(
        summary=(
            "Run `git commit` in each selected repository; give the message after -a."
        ),
        commands=(
            "pkgmgr commit -a -m '\"Fix the typo\"'",
            "pkgmgr commit --all --preview -a -m '\"Update the licence\"'",
        ),
    ),
    "checkout": ProxyHelp(
        summary=(
            "Run `git checkout` in each selected repository; can discard "
            "uncommitted changes. Takes --preview."
        ),
        commands=(
            "pkgmgr checkout -a main",
            "pkgmgr checkout --all --preview -a main",
        ),
    ),
    "reset": ProxyHelp(
        summary=(
            "Run `git reset` in each selected repository; --hard after -a "
            "deletes uncommitted changes. Takes --preview."
        ),
        commands=(
            "pkgmgr reset --preview -a --hard",
            "pkgmgr reset -a HEAD~1",
        ),
    ),
    "revert": ProxyHelp(
        summary=(
            "Run `git revert` in each selected repository; adds a commit "
            "that undoes another. Takes --preview."
        ),
        commands=(
            "pkgmgr revert --preview -a HEAD",
            "pkgmgr revert -a --no-edit HEAD",
        ),
    ),
    "rebase": ProxyHelp(
        summary=(
            "Run `git rebase` in each selected repository; rewrites its "
            "commits. --preview prints the command."
        ),
        commands=(
            "pkgmgr rebase --preview -a origin/main",
            "pkgmgr rebase -a origin/main",
        ),
    ),
    "start": ProxyHelp(
        summary=(
            "Run `docker start` in each selected repository; name the "
            "containers after -a. --preview prints the command."
        ),
        commands=("pkgmgr start mytool -a mytool-web",),
    ),
    "stop": ProxyHelp(
        summary=(
            "Run `docker stop` in each selected repository; name the "
            "containers after -a. --preview prints the command."
        ),
        commands=("pkgmgr stop mytool -a mytool-web",),
    ),
    "build": ProxyHelp(
        summary=(
            "Run `docker build` in each selected repository; give the "
            "build context after -a. --preview prints the command."
        ),
        commands=("pkgmgr build mytool -a -t mytool:dev .",),
    ),
    "up": ProxyHelp(
        summary=(
            "Run `docker compose up` in each selected repository; starts "
            "its containers. --preview prints the command."
        ),
        details=(
            "Without -d after -a the command stays attached to the "
            "containers of the first repository."
        ),
        commands=(
            "pkgmgr up -a -d",
            "pkgmgr up --all --preview -a -d",
        ),
    ),
    "down": ProxyHelp(
        summary=(
            "Run `docker compose down` in each selected repository; "
            "removes its containers. Takes --preview."
        ),
        details=("With -v after -a the volumes and their data are deleted too."),
        commands=(
            "pkgmgr down",
            "pkgmgr down --all --preview",
        ),
    ),
    "exec": ProxyHelp(
        summary=(
            "Run `docker compose exec` in each selected repository; give "
            "the service and the command after -a."
        ),
        commands=("pkgmgr exec mytool -a web ls /app",),
    ),
    "ps": ProxyHelp(
        summary=("Run `docker compose ps` in each selected repository. Reads only."),
        commands=(
            "pkgmgr ps",
            "pkgmgr ps --all",
        ),
    ),
    "restart": ProxyHelp(
        summary=(
            "Run `docker compose restart` in each selected repository. "
            "--preview prints the command."
        ),
        commands=(
            "pkgmgr restart",
            "pkgmgr restart mytool -a web",
        ),
    ),
}


def _add_proxy_identifier_arguments(parser: argparse.ArgumentParser) -> None:
    """
    Args:
        parser: the parser of a git, docker or compose command that gets
            the selection (identifiers, --all, --category, --string; no
            --tag) and --preview, --list and --args.
    """
    parser.add_argument(
        "identifiers",
        nargs="*",
        help=(
            "Repository identifier: provider/account/repository, the "
            "repository name when it is unique in the config, or the "
            "alias. Default: the repository that holds the current "
            "directory."
        ),
    )
    parser.add_argument(
        "--all",
        action="store_true",
        default=False,
        help=(
            "Select every repository in the config that is not marked "
            "ignore. A command that asks before it changes something asks "
            "once per repository; `yes | pkgmgr <command> --all` answers "
            "yes to every question."
        ),
    )
    parser.add_argument(
        "--category",
        nargs="+",
        default=[],
        help=(
            "Select the repositories whose category contains the text or "
            "matches /regex/, ignoring case. With several patterns every "
            "one must match."
        ),
    )
    parser.add_argument(
        "--string",
        default="",
        help=(
            "Select the repositories whose provider, account, repository, "
            "alias, description or directory contains the text or matches "
            "/regex/, ignoring case."
        ),
    )
    parser.add_argument(
        "--preview",
        action="store_true",
        help="Dry run: print the command instead of running it.",
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="Has no effect.",
    )
    parser.add_argument(
        "-a",
        "--args",
        nargs=argparse.REMAINDER,
        dest="extra_args",
        help=(
            "Append everything after it to the git or docker command. Must come last."
        ),
        default=[],
    )


def _proxy_has_explicit_selection(args: argparse.Namespace) -> bool:
    """
    Same semantics as in the main dispatch:
    True if the user explicitly selected repositories.
    """
    identifiers = getattr(args, "identifiers", []) or []
    use_all = getattr(args, "all", False)
    categories = getattr(args, "category", []) or []
    string_filter = getattr(args, "string", "") or ""

    # Proxy commands currently do not support --tag, so it is not checked here.
    return bool(use_all or identifiers or categories or string_filter)


def _select_repo_for_current_directory(
    ctx: CLIContext,
) -> list[dict[str, Any]]:
    """
    Heuristic: find the repository whose local directory matches the
    current working directory or is the closest parent.
    """
    cwd = os.path.abspath(os.getcwd())
    candidates: list[tuple[str, dict[str, Any]]] = []

    for repo in ctx.all_repositories:
        repo_dir = repo.get("directory")
        if not repo_dir:
            try:
                repo_dir = get_repo_dir(ctx.repositories_base_dir, repo)
            except (AttributeError, KeyError, TypeError):
                repo_dir = None
        if not repo_dir:
            continue

        repo_dir_abs = os.path.abspath(os.path.expanduser(repo_dir))
        if cwd == repo_dir_abs or cwd.startswith(repo_dir_abs + os.sep):
            candidates.append((repo_dir_abs, repo))

    if not candidates:
        return []

    # Pick the repo with the longest (most specific) path.
    candidates.sort(key=lambda item: len(item[0]), reverse=True)
    return [candidates[0][1]]


def _add_command_options(parser: argparse.ArgumentParser, subcommand: str) -> None:
    """
    Args:
        parser: the parser of one proxy command.
        subcommand: its name; pull, push and clone get options of their
            own.
    """
    if subcommand in ["pull", "clone"]:
        parser.add_argument(
            "--no-verification",
            action="store_true",
            default=False,
            help=(
                "Skip the comparison with the `verified` commit and GPG "
                "keys that the config entry of a repository can name."
            ),
        )
    if subcommand in ("pull", "push"):
        parser.add_argument(
            "-j",
            "--jobs",
            type=int,
            default=min(os.cpu_count() or 4, 8),
            help=(
                f"How many repositories to {subcommand} at the same time. "
                "Default: the number of CPUs, at most 8. Use 1 to go one "
                "by one."
            ),
        )
    if subcommand == "push":
        parser.add_argument(
            "--rewrite",
            action="store_true",
            default=False,
            help=(
                "Replace commits the remote already has, after an amend, a "
                "squash or a drop. The leases still apply: a remote that "
                "moved since the last fetch is not overwritten."
            ),
        )
        parser.add_argument(
            "--no-sign",
            action="store_true",
            default=False,
            help=(
                "Push an unsigned commit as it is instead of signing it "
                "first; the leases still apply."
            ),
        )
    if subcommand == "clone":
        parser.add_argument(
            "--clone-mode",
            choices=["ssh", "https", "shallow"],
            default="ssh",
            help=(
                "How to clone: ssh, https, or shallow, which is https "
                "with only the newest commit. Default: ssh."
            ),
        )


def register_proxy_commands(
    subparsers: argparse._SubParsersAction,
) -> None:
    """
    Args:
        subparsers: the top-level subparsers that get one command per
            entry of PROXY_COMMANDS.
    """
    for command, subcommands in PROXY_COMMANDS.items():
        for subcommand in subcommands:
            texts = PROXY_HELP[subcommand]
            tool = f"{command} {subcommand}"
            paragraphs = [
                texts.summary
                if subcommand in MORE_THAN_THE_TOOL
                else RUNS_IN_EACH.format(tool=tool),
                texts.details,
                ARGS_QUOTING if subcommand not in OWN_ARGUMENT_HANDLING else "",
                TOOL_HELP.format(tool=tool) if subcommand != "clone" else "",
            ]
            parser = subparsers.add_parser(
                subcommand,
                help=texts.summary,
                description="\n\n".join(text for text in paragraphs if text),
                epilog=examples(*texts.commands),
                formatter_class=ExamplesHelpFormatter,
            )
            _add_command_options(parser, subcommand)
            _add_proxy_identifier_arguments(parser)


def maybe_handle_proxy(args: argparse.Namespace, ctx: CLIContext) -> bool:
    """
    If the top-level command is one of the proxy subcommands
    (git / docker / docker compose), handle it here and return True.
    """
    all_proxy_subcommands = {sub for subs in PROXY_COMMANDS.values() for sub in subs}

    if args.command not in all_proxy_subcommands:
        return False

    if args.command == "push" and not _proxy_has_explicit_selection(args):
        try:
            toplevel = run(["rev-parse", "--show-toplevel"])
        except GitBaseError:
            fail(
                f"push: the current directory {os.getcwd()} is not inside a "
                "git working copy; nothing was pushed. Change into one, or "
                "pass an identifier or --all."
            )
        push_repo_dirs(
            [(toplevel, toplevel)],
            args.extra_args,
            args.preview,
            not args.no_sign,
            jobs=args.jobs,
            rewrite=args.rewrite,
        )
        sys.exit(0)

    selected = (
        get_selected_repos(args, ctx.all_repositories)
        if _proxy_has_explicit_selection(args)
        else _select_repo_for_current_directory(ctx)
    )
    if not selected:
        fail_without_selection(args.command, args)

    for command, subcommands in PROXY_COMMANDS.items():
        if args.command not in subcommands:
            continue

        if args.command == "clone":
            clone_repos(
                selected,
                ctx.repositories_base_dir,
                ctx.all_repositories,
                args.preview,
                args.no_verification,
                args.clone_mode,
            )
        elif args.command == "pull":
            pull_with_verification(
                selected,
                ctx.repositories_base_dir,
                ctx.all_repositories,
                args.extra_args,
                args.no_verification,
                args.preview,
                jobs=args.jobs,
            )
        elif args.command == "push":
            push_in_parallel(
                selected,
                ctx.repositories_base_dir,
                ctx.all_repositories,
                args.extra_args,
                args.preview,
                not args.no_sign,
                jobs=args.jobs,
                rewrite=args.rewrite,
            )
        else:
            exec_proxy_command(
                command,
                selected,
                ctx.repositories_base_dir,
                ctx.all_repositories,
                args.command,
                args.extra_args,
                args.preview,
            )

        sys.exit(0)

    return True
