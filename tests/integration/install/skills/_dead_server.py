from __future__ import annotations

import threading
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer


class _Refusal(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        self.send_response(self.server.status)
        self.send_header("WWW-Authenticate", "Basic")
        self.send_header("Content-Type", self.server.kind)
        self.send_header("Content-Length", str(len(self.server.body)))
        self.end_headers()
        self.wfile.write(self.server.body)

    def log_message(self, *_args: object) -> None:
        pass


def _line(text: str) -> bytes:
    """
    Returns:
        The text as one line of the protocol of git, its length in front.
    """
    return f"{len(text) + 4:04x}{text}".encode()


@contextmanager
def dead_server(status: int, error: str = "") -> Iterator[str]:
    """
    Args:
        status: how it answers every request.
        error: what it says to git, with the status 200 as an error of git
            itself, else as the text of its answer; "" for an empty one.

    Yields:
        The address of an HTTP server on this machine.
    """
    with HTTPServer(("127.0.0.1", 0), _Refusal) as server:
        server.status = status
        server.kind, server.body = "text/plain", error.encode()
        if error and status == 200:
            hello = _line("# service=git-upload-pack\n") + b"0000"
            server.kind = "application/x-git-upload-pack-advertisement"
            server.body = hello + _line(f"ERR {error}\n")
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/"
        finally:
            server.shutdown()
            thread.join()
