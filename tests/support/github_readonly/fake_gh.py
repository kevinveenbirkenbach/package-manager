"""
Args:
    FAKE_GH_STATE: JSON file; "api" maps a config dir's name (an owner
        login, "gh" for the operator's, "probe" for setup's temporary probe
        dirs) to {"METHOD /path": {"status", "headers", "body"}};
        "login_fails" makes `auth login` fail; "keyring_token" and
        "keyring_api" ({"METHOD /path": answer}) answer `auth token` and
        `api` in every dir whose process can reach the D-Bus session bus, as
        gh's keyring lookup does; "shadow" maps a config dir's name to a
        token `auth token` answers there even with the bus blocked;
        "passthrough_exit" is the exit code of any other gh command (an
        `api` call without --include included), which prints its argv as
        JSON.
    FAKE_GH_LOG: JSON-lines file receiving argv, config dir, which token and
        clone variables reached the process, whether the keyring was blocked
        and whether DBUS_SESSION_BUS_PID was set.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from pkgmgr.core.credentials.github_readonly.gh import (
    CLONE_VARIABLES,
    DBUS_ADDRESS,
    DBUS_PID,
    NO_KEYRING,
    OVERRIDES,
)
from pkgmgr.core.credentials.github_readonly.setup import PROBE_PREFIX

NOT_FOUND = {"status": 404}


def _keyring_blocked() -> bool:
    return os.environ.get(DBUS_ADDRESS) == NO_KEYRING


def _dir_name(conf: Path) -> str:
    return "probe" if conf.name.startswith(PROBE_PREFIX) else conf.name


def _log(args: list[str], conf: Path) -> None:
    entry = {
        "args": args,
        "config": str(conf),
        "overrides": [
            key for key in (*OVERRIDES, *CLONE_VARIABLES) if key in os.environ
        ],
        "keyring_blocked": _keyring_blocked(),
        "dbus_pid": DBUS_PID in os.environ,
    }
    with open(os.environ["FAKE_GH_LOG"], "a", encoding="utf-8") as log:
        log.write(json.dumps(entry) + "\n")


def _keyring(state: dict) -> str:
    return "" if _keyring_blocked() else state.get("keyring_token", "")


def _auth_token(state: dict, conf: Path, hosts: Path) -> int:
    token = _keyring(state) or state.get("shadow", {}).get(_dir_name(conf), "")
    if token:
        print(token)
        return 0
    if not hosts.exists():
        print("no oauth token found for github.com", file=sys.stderr)
        return 1
    print(hosts.read_text(encoding="utf-8").split("oauth_token: ", 1)[1].split()[0])
    return 0


def _auth_login(state: dict, conf: Path, hosts: Path) -> int:
    token = sys.stdin.read().strip()
    if state.get("login_fails"):
        print("error validating token: HTTP 401", file=sys.stderr)
        return 1
    hosts.write_text(
        f"github.com:\n    oauth_token: {token}\n    user: agent\n", encoding="utf-8"
    )
    (conf / "config.yml").write_text("version: 1\n", encoding="utf-8")
    return 0


def _api(state: dict, conf: Path, args: list[str]) -> int:
    method = args[args.index("--method") + 1]
    if _keyring(state):
        answers = state.get("keyring_api", {})
    else:
        answers = state.get("api", {}).get(_dir_name(conf), {})
    route = f"{method} {args[-1]}"
    try:
        answer = answers[route]
    except KeyError:
        answer = NOT_FOUND
    print(f"HTTP/2.0 {answer['status']} X")
    for key, value in answer.get("headers", {}).items():
        print(f"{key}: {value}")
    print()
    if "body" in answer:
        print(json.dumps(answer["body"]))
    return 0 if answer["status"] < 400 else 1


def main() -> int:
    state = json.loads(Path(os.environ["FAKE_GH_STATE"]).read_text(encoding="utf-8"))
    args = sys.argv[1:]
    conf = Path(os.environ["GH_CONFIG_DIR"])
    _log(args, conf)
    hosts = conf / "hosts.yml"
    if args[:2] == ["auth", "token"]:
        return _auth_token(state, conf, hosts)
    if args[:2] == ["auth", "login"]:
        return _auth_login(state, conf, hosts)
    if args[:2] == ["api", "--include"]:
        return _api(state, conf, args)
    print(json.dumps(args))
    return state["passthrough_exit"]


if __name__ == "__main__":
    sys.exit(main())
