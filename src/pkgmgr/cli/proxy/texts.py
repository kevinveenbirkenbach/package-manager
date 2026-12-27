from __future__ import annotations

from dataclasses import dataclass

MORE_THAN_THE_TOOL = frozenset({"clone", "push"})
RUNS_IN_EACH = (
    "Run `{tool}` in the directory of each selected repository. A "
    "repository whose directory is missing is skipped; the exit code is 1 when "
    "you named it."
)
TOOL_HELP = "See `{tool} --help` for the arguments that -a passes on."
ARGS_AS_TYPED = (
    "Everything after -a reaches the command word by word as typed; no shell "
    "reads it a second time."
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
            "A config entry can name a `verified` commit or GPG keys. pkgmgr "
            "then fetches first, checks the fetched commit and merges exactly "
            "that one. When it does not match, pkgmgr asks before it pulls; "
            "--no-verification and --preview skip the check. Without any "
            "signed version of a repository that pins keys nothing is pulled, "
            "also with --no-verification. A failed or declined pull does not "
            "stop the others; pkgmgr then exits 1."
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
            "to every push URL of its remote; --preview prints the steps."
        ),
        details=(
            "The branch goes to the branch of the same name, on every push URL "
            "of one remote: the one git is set to push the branch to, else its "
            "upstream's, else origin. Without an identifier pkgmgr pushes the "
            "working copy that holds the current directory, also when it is "
            "not in the config. Tags stay local unless you pass them on, for "
            "example with -a --follow-tags. Git hooks do not run.\n\n"
            "The newest commit is signed first, which gives it a new hash, "
            "unless it is signed already, or a branch or tag of that remote or "
            "the upstream of the branch has it. An unsigned commit of somebody "
            "else is never signed and stops the push. --no-sign pushes both "
            "kinds as they are.\n\n"
            "pkgmgr stops and overwrites nothing when the remote has commits "
            "whose work the branch lacks, unless --rewrite is given, when the "
            "newest commit has no good signature, or when a setting in the "
            "repository's own git config could run a program or reroute the "
            "push. A dry run makes the same checks and prints the signing and "
            "the pushes instead of running them. It does not find out whether "
            "your key can sign."
        ),
        commands=(
            "pkgmgr push --preview",
            "pkgmgr push",
            "pkgmgr push --all -j 1",
        ),
    ),
    "clone": ProxyHelp(
        summary=(
            "Clone each selected repository, or the one at an address, into "
            "the repositories directory; skips one that exists."
        ),
        details=(
            "The target is "
            "<repositories>/<provider>/<account>/<repository>. An address "
            "starts with https://, ssh:// or git@. pkgmgr clones it and then "
            "adds its entry to the user config; from then on it belongs to "
            "--all. For a name the config entry says where it comes from. "
            "After a failed ssh clone pkgmgr asks whether to try https. A new clone "
            "is compared with the `verified` commit or keys of its config "
            "entry. When it does not match, pkgmgr asks; without a yes the "
            "clone stays where it is and the exit code is 1. "
            "--no-verification skips that check. Without any signed version of "
            "a repository that pins keys no clone stays, also with "
            "--no-verification."
        ),
        commands=(
            "pkgmgr clone https://github.com/alice/mytool",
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
            'pkgmgr commit -a -m "Fix the typo"',
            'pkgmgr commit --all --preview -a -m "Update the licence"',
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


def description(command: str, subcommand: str) -> str:
    """
    Args:
        command: the tool a proxy command runs, such as git.
        subcommand: the proxy command, such as pull.

    Returns:
        The text that the --help of the proxy command prints above its
        options.
    """
    texts = PROXY_HELP[subcommand]
    tool = f"{command} {subcommand}"
    paragraphs = [
        texts.summary
        if subcommand in MORE_THAN_THE_TOOL
        else RUNS_IN_EACH.format(tool=tool),
        texts.details,
        ARGS_AS_TYPED,
        TOOL_HELP.format(tool=tool),
    ]
    return "\n\n".join(text for text in paragraphs if text)
