from __future__ import annotations

import base64
import re
import termios
import unittest
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Event, Thread

from pkgmgr.cli.dispatch import dispatch_command
from pkgmgr.cli.parser import create_parser
from tests.integration.update._shell import Shell
from tests.support.cli import context_of, repositories_of
from tests.support.git_sandbox import AUTHOR, git, isolated_root

ASKING_SSH = Path(__file__).with_name("asks_on_the_terminal.sh")
QUESTION = re.compile(r"((?:Username|Password) for '[^']*'): ")


class _Server(ThreadingHTTPServer):
    """
    Attributes:
        got: the passwords it was sent, without the empty one that git tries before
            it asks.
        is_open: when it begins to answer.
    """

    daemon_threads = True
    got: list[str]
    is_open: Event


class _WantsAPassword(BaseHTTPRequestHandler):
    server: _Server

    def do_GET(self) -> None:
        self.server.is_open.wait()
        sent = self.headers.get("Authorization", "").partition(" ")[2]
        password = base64.b64decode(sent).decode().partition(":")[2]
        if password:
            self.server.got.append(password)
        self.send_response(401)
        self.send_header("WWW-Authenticate", 'Basic realm="test"')
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *_: object) -> None:
        pass


class PasswordCase(unittest.TestCase):
    """
    Attributes:
        repos: two repositories, `one` and `two`.
        servers: the server of each by its host and port.
    """

    def setUp(self) -> None:
        self.root = Path(isolated_root(self, AUTHOR))
        self.servers: dict[str, _Server] = {}
        self.repos = repositories_of("alice", "one", "two")

    def _checkout(self, name: str, address: str) -> Path:
        folder = self.root / "base" / "github.com" / "alice" / name
        git(self.root, "init", "-q", str(folder))
        git(folder, "commit", "-q", "--allow-empty", "-m", "first")
        git(folder, "remote", "add", "origin", address)
        branch = git(folder, "branch", "--show-current")
        git(folder, "config", f"branch.{branch}.remote", "origin")
        git(folder, "config", f"branch.{branch}.merge", f"refs/heads/{branch}")
        return folder

    def _behind_servers(self, user: str) -> list[str]:
        """
        Args:
            user: who the addresses name, "" for nobody.

        Returns:
            The host and port of a server for each repository.
        """
        for repo in self.repos:
            server = _Server(("127.0.0.1", 0), _WantsAPassword)
            server.got = []
            server.is_open = Event()
            server.is_open.set()
            self.addCleanup(server.server_close)
            host = f"127.0.0.1:{server.server_port}"
            name = repo["repository"]
            self._checkout(name, f"http://{user}{host}/{name}.git")
            self.servers[host] = server
        return [*self.servers]

    def _run(self, command: str, *options: str) -> None:
        ctx = context_of(self.repos, self.root / "base", self.root)
        words = [command, "--all", "--jobs", "2", *options]
        dispatch_command(create_parser("pkgmgr").parse_args(words), ctx)

    def _shell(self, job: Callable[[], None], in_front: bool) -> Shell:
        shell = Shell(self, job, in_front)
        for server in self.servers.values():
            Thread(target=server.serve_forever, daemon=True).start()
            self.addCleanup(server.shutdown)
        return shell

    def _answered(self, shell: Shell) -> list[list[str]]:
        """
        Args:
            shell: where somebody types "key to ADDRESS" when a password is asked for,
                and "me" for a name.

        Returns:
            What it asked for between two answers, until the command ended.
        """
        asked = []
        while questions := shell.next(QUESTION.findall):
            asked.append(questions)
            what, _, where = questions[-1].partition(" for ")
            self.assertFalse(shell.is_set(termios.TOSTOP))
            self.assertTrue(shell.becomes(termios.ECHO, what == "Username"))
            shell.type("me\n" if what == "Username" else f"key to {where}\n")
        self.assertTrue(shell.has_ended(), shell.shown)
        return asked

    def _passwords(self, hosts: list[str]) -> list[list[str]]:
        return [[f"Password for 'http://me@{host}'"] for host in hosts]

    def _assert_each_got_its_own(self) -> None:
        for host, server in self.servers.items():
            self.assertEqual({*server.got}, {f"key to 'http://me@{host}'"})

    def _asks_in_order(self, job: Callable[[], None]) -> Shell:
        """
        Args:
            job: a command that needs the password of each server.

        Returns:
            Where it ran, after each server got its own password and nobody saw one.
        """
        hosts = self._behind_servers("me@")
        shell = self._shell(job, in_front=True)

        self.assertEqual(self._answered(shell), self._passwords(hosts), shell.shown)

        self._assert_each_got_its_own()
        self.assertNotIn("key to", shell.shown)
        self.assertTrue(shell.is_set(termios.ECHO))
        return shell
