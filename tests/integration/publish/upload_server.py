from __future__ import annotations

import os
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import patch

BUILD = """
import sys
from pathlib import Path

if "--help" not in sys.argv:
    out, source = sys.argv[2:4]
    Path(out, f"{Path(source).name}-1.0.0.tar.gz").write_text("package")
"""
TWINE = """
import sys
import urllib.request

if "--help" not in sys.argv:
    url = sys.argv[sys.argv.index("--repository-url") + 1]
    name = sys.argv[-1].rpartition("/")[2]
    try:
        urllib.request.urlopen(url + name, data=b"package")
    except OSError as exc:
        sys.exit(str(exc))
"""


def upload_server(case: unittest.TestCase, refused: set[str]) -> list[str]:
    """
    Args:
        case: the test whose cleanups stop the server and restore everything.
        refused: the projects whose packages the server refuses, read at each
            upload.

    Returns:
        The projects whose package it took so far. Until the end of the test
        `pkgmgr publish` uploads there, with programs in the place of build and
        twine that need nothing installed.
    """
    taken: list[str] = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            self.rfile.read(int(self.headers["Content-Length"]))
            project = self.path.strip("/").rpartition("-")[0]
            if project not in refused:
                taken.append(project)
            self.send_response(403 if project in refused else 200)
            self.end_headers()

        def log_message(self, *_args: object) -> None:
            return

    server = HTTPServer(("127.0.0.1", 0), Handler)
    case.addCleanup(server.server_close)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    case.addCleanup(server.shutdown)
    tools = Path(os.environ["HOME"], "tools")
    for name, code in (("build", BUILD), ("twine", TWINE)):
        folder = tools / name
        folder.mkdir(parents=True)
        Path(folder, "__init__.py").touch()
        Path(folder, "__main__.py").write_text(code, encoding="utf-8")
    environ = {"PYTHONPATH": str(tools), "PKGMGR_PYPI_TOKEN": "t", "no_proxy": "*"}
    for patcher in (
        patch.dict(os.environ, environ),
        patch.dict(
            "pkgmgr.actions.publish.workflow.UPLOAD_URLS",
            {"pypi.org": f"http://127.0.0.1:{server.server_port}/"},
        ),
    ):
        patcher.start()
        case.addCleanup(patcher.stop)
    return taken
