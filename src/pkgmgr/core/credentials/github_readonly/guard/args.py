from __future__ import annotations

import re
from dataclasses import dataclass, field

END_OF_OPTIONS = "--"
REPO_FLAGS = ("-R", "--repo")
OTHER_REPO_FLAGS = ("--branch-repo", "--source")
OWNER_FLAGS = ("-o", "--org", "--owner", "--source-owner", "--target-owner")
REPO_LIST_FLAGS = ("-r", "--repos")
SEARCH_FLAGS = ("-S", "--search")
VALUE_FLAGS = frozenset(
    {
        *REPO_FLAGS,
        *OWNER_FLAGS,
        "--branch-repo",
        "-A",
        "--assignee",
        "--author",
        "-B",
        "--base",
        "-F",
        "-H",
        "--head",
        "--header",
        "-L",
        "--limit",
        *SEARCH_FLAGS,
        "-X",
        "--method",
        "-b",
        "--body",
        "--branch",
        "-l",
        "--label",
        "-q",
        "--jq",
        "--state",
        "-t",
        "--template",
        "--title",
        "--json",
        "--field",
        "--raw-field",
        "--hostname",
        "--input",
        "--cache",
        "--preview",
    }
)
BOOLEAN_FLAGS = frozenset({"--web", "-h", "--help"})
WEB = frozenset({"-w"})
COMMAND_VALUE_FLAGS = {
    "api": frozenset({"-f", "-p"}),
    "secret": frozenset(REPO_LIST_FLAGS),
    "variable": frozenset(REPO_LIST_FLAGS),
}
LISTS = (["issue", "list"], ["pr", "list"])
LIST_VALUE_FLAGS = frozenset({"-a", "-s"})
COMMAND_BOOLEAN_FLAGS = {
    "api": frozenset(
        {"-i", "--include", "--paginate", "--slurp", "--silent", "--verbose"}
    ),
    "issue": WEB,
    "pr": WEB,
    "repo": WEB,
}
SUBCOMMAND_FLAGS = {
    "issue": frozenset({"-l"}),
    "repo": frozenset({"-h"}),
    "workflow": frozenset({"--json"}),
}
ATTACHED = "="


@dataclass(frozen=True)
class Option:
    """
    Args:
        name: the flag as written, such as -R or --repo.
        value: its value, None for a flag taken as boolean; for a shorthand of
            unknown arity what follows it in the same argument.
        sure: whether gh surely reads the argument as this flag, False when
            it may be the value of a preceding flag.
    """

    name: str
    value: str | None
    sure: bool


@dataclass
class Parsed:
    """
    Args:
        exact: whether the arguments have one reading only.
        options: every flag in the arguments, in order.
        positionals: every argument that may be positional under any
            reading of the flags of unknown arity.
    """

    exact: bool
    options: list[Option] = field(default_factory=list)
    positionals: list[str] = field(default_factory=list)


class _Parser:
    """
    Attributes:
        values: the flags that take a value in every subcommand.
        booleans: the flags that take none in every subcommand; one that is
            in neither set, SUBCOMMAND_FLAGS included, has an unknown arity.
    """

    def __init__(self, args: list[str]) -> None:
        command = args[0] if args else ""
        unclear = SUBCOMMAND_FLAGS.get(command, frozenset())
        values = VALUE_FLAGS | COMMAND_VALUE_FLAGS.get(command, frozenset())
        if args[:2] in LISTS:
            values |= LIST_VALUE_FLAGS
        booleans = BOOLEAN_FLAGS | COMMAND_BOOLEAN_FLAGS.get(command, frozenset())
        self.args = args
        self.values = values - unclear
        self.booleans = booleans - unclear
        self.parsed = Parsed(exact=True)
        self.index = 0
        self.unsure = False
        self.beyond = False

    def take(self, sure: bool) -> str:
        """
        Args:
            sure: whether the flag taking the value surely is one.

        Returns:
            The next argument as a flag value, "" when there is none; when
            the flag may be no flag, the argument is also read on its own.
        """
        if self.index >= len(self.args):
            return ""
        value = self.args[self.index]
        if sure:
            self.index += 1
        else:
            self.unsure = True
        return value

    def long(self, arg: str, sure: bool) -> None:
        name, attached, value = arg.partition(ATTACHED)
        if attached:
            self.parsed.options.append(Option(name, value, sure))
        elif name in self.values:
            self.parsed.options.append(Option(name, self.take(sure), sure))
        else:
            self.parsed.options.append(Option(name, None, sure))
            self.unsure = name not in self.booleans

    def short(self, arg: str, sure: bool) -> None:
        letters = arg[1:]
        for position, letter in enumerate(letters):
            name = f"-{letter}"
            rest = letters[position + 1 :]
            if name in self.values or rest.startswith(ATTACHED):
                value = rest.removeprefix(ATTACHED) if rest else self.take(sure)
                self.parsed.options.append(Option(name, value, sure))
                return
            known = name in self.booleans
            self.parsed.options.append(Option(name, None if known else rest, sure))
            sure = sure and known
        self.unsure = f"-{letters[-1]}" not in self.booleans

    def run(self) -> Parsed:
        while self.index < len(self.args):
            arg = self.args[self.index]
            self.index += 1
            sure = not (self.unsure or self.beyond)
            self.parsed.exact &= sure
            self.unsure = False
            if arg == END_OF_OPTIONS:
                self.parsed.positionals += self.args[self.index :]
                if sure:
                    break
                self.beyond = True
            elif arg.startswith("--"):
                self.long(arg, sure)
            elif arg.startswith("-") and len(arg) > 1:
                self.short(arg, sure)
            else:
                self.parsed.positionals.append(arg)
        return self.parsed


def parse(gh_args: list[str]) -> Parsed:
    """
    Args:
        gh_args: the arguments handed to gh, its command first.

    Returns:
        The flags and the possible positionals as pflag reads them, with
        every flag not known to take a value read as boolean; where that
        reading may be wrong, both readings are kept: the flag is marked
        unsure and an argument it may consume counts as positional too.
    """
    return _Parser(gh_args).run()


def flag_values(parsed: Parsed, names: tuple[str, ...]) -> list[Option]:
    """
    Args:
        parsed: the parsed gh arguments.
        names: the flag names meant.

    Returns:
        Every option of those names that carries a non-empty value.
    """
    return [o for o in parsed.options if o.name in names and o.value]


def flag_repo(gh_args: list[str]) -> str:
    """
    Args:
        gh_args: the arguments handed to gh.

    Returns:
        The value of the last -R/--repo flag gh surely reads as one, in
        any form pflag accepts (-R X, --repo X, --repo=X, -RX, -R=X, and -R
        bundled after known boolean shorthands as in -wR X), empty when
        there is none or the last one is empty.
    """
    sure = [o for o in parse(gh_args).options if o.name in REPO_FLAGS and o.sure]
    return sure[-1].value or "" if sure else ""


GITHUB_URL = re.compile(
    r"(?:^|[^A-Za-z0-9.-])(?P<host>(?:[A-Za-z0-9-]+\.)*github\.com)[/:]+"
    r"(?P<owner>[^/:?#\s]+)",
    re.IGNORECASE,
)
API_HOST = "api.github.com"


def url_owners(text: str, api: bool) -> list[str]:
    """
    Args:
        text: one gh argument, a flag value included.
        api: whether it belongs to `gh api`, which checks its paths itself.

    Returns:
        The owner of every github.com web or git URL inside it (any
        *.github.com host, with or without scheme, the API host only without
        api).
    """
    return [
        match.group("owner")
        for match in GITHUB_URL.finditer(text)
        if not (api and match.group("host").lower() == API_HOST)
    ]
