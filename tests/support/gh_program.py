from __future__ import annotations

import json
import socketserver
import sys
import threading
import unittest
from pathlib import Path
from typing import Any

from tests.unit.pkgmgr.actions.repository.configure.fake_gh import (
    GITHUB_ORIGIN,
    Result,
    SettlingGh,
)

_PROGRAM = """#!{python} -IS
import json
import os
import socket
import sys

fed = sys.argv[1] == "secret" or "--input" in sys.argv
call = {{
    "args": sys.argv[1:],
    "environment": dict(os.environ),
    "input": sys.stdin.read() if fed else None,
}}
with socket.create_connection(("127.0.0.1", {port})) as link:
    link.sendall(json.dumps(call).encode() + b"\\n")
    code, out, err = json.loads(link.makefile().readline())
sys.stdout.write(out)
sys.stderr.write(err)
sys.exit(code)
"""


class _Server(socketserver.TCPServer):
    github: GhProgram


class _Handler(socketserver.StreamRequestHandler):
    server: _Server

    def handle(self) -> None:
        done = self.server.github.answer(json.loads(self.rfile.readline()))
        self.wfile.write(json.dumps(done[1:]).encode() + b"\n")


class GhProgram(SettlingGh):
    """
    Args:
        case: the test whose cleanups stop the server behind the program.
        folder: the directory on PATH that gets an executable named gh.
        routes: REST path -> JSON body before the first write, as SettlingGh
            takes them; a secret that was set is listed from then on.
        watched: the secret no call may carry in an argument or in its
            environment.

    Attributes:
        path: the executable.
        exposed: each place that carried the watched secret.
    """

    def __init__(
        self,
        case: unittest.TestCase,
        folder: Path,
        routes: dict[str, Any],
        watched: str,
    ) -> None:
        super().__init__(routes, GITHUB_ORIGIN)
        self.watched = watched
        self.exposed: list[str] = []
        self.path = folder / "gh"
        server = _Server(("127.0.0.1", 0), _Handler)
        server.github = self
        case.addCleanup(server.server_close)
        case.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        program = _PROGRAM.format(python=sys.executable, port=server.server_address[1])
        self.path.write_text(program, encoding="utf-8")
        self.path.chmod(0o700)

    def answer(self, call: dict[str, Any]) -> Result:
        """
        Args:
            call: args, environment and input of one run of the program.

        Returns:
            What gh prints and the status it ends with.
        """
        places = {"an argument": " ".join(call["args"]), **call["environment"]}
        self.exposed += [name for name, text in places.items() if self.watched in text]
        fed = {} if call["input"] is None else {"input": call["input"]}
        return self(["gh", *call["args"]], **fed)

    def _secret(self, args: list[str], kwargs: dict) -> Result:
        done = super()._secret(args, kwargs)
        name, environment, _ = self.secrets[-1]
        scope = "actions" if environment is None else f"environments/{environment}"
        self.routes[f"repos/o/r/{scope}/secrets"]["secrets"].append({"name": name})
        return done
