from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path

HOST = "github.com"
OVERRIDES = (
    "GH_TOKEN",
    "GITHUB_TOKEN",
    "GH_ENTERPRISE_TOKEN",
    "GITHUB_ENTERPRISE_TOKEN",
)
STATUS_LINE = re.compile(r"^HTTP/\S+ (\d{3})")
DBUS_ADDRESS = "DBUS_SESSION_BUS_ADDRESS"
DBUS_PID = "DBUS_SESSION_BUS_PID"
CLONE_VARIABLES = ("GIT_DIR", "GIT_WORK_TREE")
NO_KEYRING = "unix:path=/nonexistent/pkgmgr-github-readonly-no-keyring"


def runtime_env(config_dir: Path, extra: dict[str, str]) -> dict[str, str]:
    """
    Args:
        config_dir: the gh config dir the child reads.
        extra: variables set on top, as an agent runtime's settings env does.

    Returns:
        This process's environment without any token variable, with extra
        and GH_CONFIG_DIR set: what a gh started by the operator or by an
        agent runtime sees, the keyring included.
    """
    env = {key: value for key, value in os.environ.items() if key not in OVERRIDES}
    env.update(extra)
    env["GH_CONFIG_DIR"] = str(config_dir)
    return env


def child_env(config_dir: Path) -> dict[str, str]:
    """
    Args:
        config_dir: the gh config dir the child reads.

    Returns:
        The runtime_env of config_dir with the D-Bus session bus
        unreachable, so gh never reads or writes the keyring and answers
        from hosts.yml only, and without the variables that name another
        clone than the current directory's.
    """
    env = runtime_env(config_dir, {DBUS_ADDRESS: NO_KEYRING})
    unset = (DBUS_PID, *CLONE_VARIABLES)
    return {key: value for key, value in env.items() if key not in unset}


def run(
    env: dict[str, str], *args: str, stdin: str | None = None
) -> subprocess.CompletedProcess[str]:
    """
    Args:
        env: the complete environment of the gh process.
        args: the gh arguments.
        stdin: text fed to gh's standard input, None for none.

    Returns:
        The finished gh process with captured text output.
    """
    return subprocess.run(
        ["gh", *args],
        input=stdin,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def passthrough(config_dir: Path, args: list[str]) -> int:
    """
    Args:
        config_dir: the gh config dir to run against, keyring blocked.
        args: the gh arguments.

    Returns:
        gh's exit code; its standard streams stay this process's.
    """
    return subprocess.run(
        ["gh", *args], env=child_env(config_dir), check=False
    ).returncode


def gh(
    config_dir: Path, *args: str, stdin: str | None = None
) -> subprocess.CompletedProcess[str]:
    """
    Args:
        config_dir: the gh config dir to run against, keyring blocked.
        args: the gh arguments.
        stdin: text fed to gh's standard input, None for none.

    Returns:
        The finished gh process with captured text output.
    """
    return run(child_env(config_dir), *args, stdin=stdin)


def env_token(env: dict[str, str]) -> str:
    """
    Args:
        env: the complete environment of the gh process.

    Returns:
        The token gh answers with for github.com, empty when it has none.
    """
    done = run(env, "auth", "token", "--hostname", HOST)
    return done.stdout.strip() if done.returncode == 0 else ""


def token_of(config_dir: Path) -> str:
    """
    Args:
        config_dir: the gh config dir to ask, keyring blocked.

    Returns:
        The token gh holds for github.com there, empty when it holds none.
    """
    return env_token(child_env(config_dir))


def parse_include(text: str) -> tuple[int, dict[str, str], object]:
    """
    Args:
        text: the standard output of `gh api --include`.

    Returns:
        The status, lower-cased headers and JSON body; status 0 when gh
        printed no status line.
    """
    head, _, body = text.replace("\r\n", "\n").partition("\n\n")
    lines = head.splitlines()
    match = STATUS_LINE.match(lines[0]) if lines else None
    if not match:
        return 0, {}, {}
    headers = {}
    for raw in lines[1:]:
        key, _, value = raw.partition(":")
        headers[key.strip().lower()] = value.strip()
    try:
        data = json.loads(body) if body.strip() else {}
    except json.JSONDecodeError:
        data = {}
    return int(match.group(1)), headers, data


def env_api(
    env: dict[str, str], method: str, path: str
) -> tuple[int, dict[str, str], dict]:
    """
    Args:
        env: the complete environment of the gh process.
        method: the HTTP method.
        path: the API path.

    Returns:
        The status, lower-cased headers and the JSON body, {} when the body
        is no object.
    """
    done = run(env, "api", "--include", "--method", method, path)
    status, headers, body = parse_include(done.stdout)
    return status, headers, body if isinstance(body, dict) else {}


def api(config_dir: Path, method: str, path: str) -> tuple[int, dict[str, str], dict]:
    """
    Args:
        config_dir: the gh config dir whose login calls the API, keyring
            blocked.
        method: the HTTP method.
        path: the API path.

    Returns:
        The status, lower-cased headers and the JSON body, {} when the body
        is no object.
    """
    return env_api(child_env(config_dir), method, path)
