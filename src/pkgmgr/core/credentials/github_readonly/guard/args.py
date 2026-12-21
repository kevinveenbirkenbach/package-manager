from __future__ import annotations

import re
from dataclasses import dataclass, field

END_OF_OPTIONS = "--"
REPO_FLAGS = ("-R", "--repo")
OWNER_FLAGS = ("-o", "--org", "--owner")
VALUE_FLAGS = frozenset(
    {
        *REPO_FLAGS,
        *OWNER_FLAGS,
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
        "-S",
        "--search",
        "-X",
        "--method",
        "-a",
        "-b",
        "--body",
        "--branch",
        "-l",
        "--label",
        "-q",
        "--jq",
        "-s",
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
COMMAND_VALUE_FLAGS = {"api": frozenset({"-f", "-p"})}
COMMAND_BOOLEAN_FLAGS = {
    "api": frozenset(
        {"-i", "--include", "--paginate", "--slurp", "--silent", "--verbose"}
    ),
    "issue": WEB,
    "pr": WEB,
    "repo": WEB,
}
ATTACHED = "="


@dataclass(frozen=True)
class Option:
    """
    Args:
        name: the flag as written, such as -R or --repo.
        value: its value, None for a flag taken as boolean.
        sure: whether gh surely reads the argument as this flag, False when
            it may be the value of a preceding flag of unknown arity.
    """

    name: str
    value: str | None
    sure: bool


@dataclass
class Parsed:
    """
    Args:
        options: every flag in the arguments, in order.
        positionals: every argument that may be positional under any
            reading of the flags of unknown arity.
    """

    options: list[Option] = field(default_factory=list)
    positionals: list[str] = field(default_factory=list)


class _Parser:
    def __init__(self, args: list[str]) -> None:
        command = args[0] if args else ""
        self.args = args
        self.values = VALUE_FLAGS | COMMAND_VALUE_FLAGS.get(command, frozenset())
        self.booleans = BOOLEAN_FLAGS | COMMAND_BOOLEAN_FLAGS.get(command, frozenset())
        self.parsed = Parsed()
        self.index = 0
        self.unsure = False
        self.beyond = False

    def take(self, sure: bool) -> str:
        """
        Args:
            sure: whether the flag taking the value surely is one.

        Returns:
            The next argument as a flag value, "" when there is none; when
            the flag may be no flag, the argument counts as positional too.
        """
        if self.index >= len(self.args):
            return ""
        value = self.args[self.index]
        self.index += 1
        if not sure:
            self.parsed.positionals.append(value)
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
            self.parsed.options.append(Option(name, None, sure))
            sure = sure and name in self.booleans
        self.unsure = f"-{letters[-1]}" not in self.booleans

    def run(self) -> Parsed:
        while self.index < len(self.args):
            arg = self.args[self.index]
            self.index += 1
            sure = not (self.unsure or self.beyond)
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
        The value of the first -R/--repo flag gh surely reads as one, in
        any form pflag accepts (-R X, --repo X, --repo=X, -RX, -R=X, and -R
        bundled after known boolean shorthands as in -wR X), empty when
        there is none.
    """
    sure = [o.value or "" for o in flag_values(parse(gh_args), REPO_FLAGS) if o.sure]
    return sure[0] if sure else ""


GITHUB_URL = re.compile(
    r"(?:^|[^A-Za-z0-9.-])(?P<host>(?:[A-Za-z0-9-]+\.)*github\.com)[/:]+"
    r"(?P<owner>[^/:?#\s]+)",
    re.IGNORECASE,
)
API_HOST = "api.github.com"


def url_owners(text: str) -> list[str]:
    """
    Args:
        text: one gh argument, a flag value included.

    Returns:
        The owner of every github.com web or git URL inside it (any
        *.github.com host but the API host, with or without scheme).
    """
    return [
        match.group("owner")
        for match in GITHUB_URL.finditer(text)
        if match.group("host").lower() != API_HOST
    ]
