from __future__ import annotations

import json
import sys
from dataclasses import fields

from pkgmgr.cli.context import CLIContext
from pkgmgr.core.credentials.rotation import (
    RotateOptions,
    Rotation,
    RotationError,
    StateStore,
    SystemIO,
    default_state_path,
)

from .github_readonly import handle_github_readonly


def _options(args) -> RotateOptions:
    given = {
        option.name: getattr(args, option.name, None)
        for option in fields(RotateOptions)
    }
    given["repos"] = tuple(given["repos"])
    return RotateOptions(
        **{name: value for name, value in given.items() if value is not None}
    )


def _print_rows(rotation: Rotation, as_json: bool) -> None:
    rows = rotation.rows()
    if as_json:
        print(json.dumps(rows, indent=2))
        return
    width = max(len(row["name"]) for row in rows)
    print(f"{'CREDENTIAL':<{width}}  {'LAST ROTATED':<25}  STATE")
    for row in rows:
        last = row["last_rotated"] if row["last_rotated"] else "never"
        print(f"{row['name']:<{width}}  {last:<25}  {row['state']}")


def handle_rotate(args) -> None:
    rotation = Rotation(SystemIO(), StateStore(default_state_path()))
    actions = {
        "start": rotation.start,
        "verify": rotation.verify,
        "complete": rotation.complete,
    }
    try:
        if args.rotate_action == "list":
            _print_rows(rotation, args.json)
            return
        code = actions[args.rotate_action](args.name, args.target, _options(args))
    except RotationError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        sys.exit(2)
    except (KeyboardInterrupt, EOFError):
        print("\n[ABORTED] Nothing more was changed.", file=sys.stderr)
        sys.exit(130)
    if code:
        sys.exit(code)


HANDLERS = {"rotate": handle_rotate, "github-readonly": handle_github_readonly}


def handle_credentials(args, _ctx: CLIContext) -> None:
    HANDLERS[args.credentials_command](args)
