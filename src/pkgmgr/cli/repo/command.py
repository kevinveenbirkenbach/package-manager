from __future__ import annotations

import sys
from pathlib import Path

import yaml

from pkgmgr.actions.repository.configure import DeclarationError, load
from pkgmgr.cli.context import CLIContext


def handle_repo(args, _ctx: CLIContext) -> None:
    directory = Path(args.directory)
    try:
        declaration = load(directory)
    except DeclarationError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        sys.exit(2)
    if declaration is None:
        print(f"[repo configure] {directory}: not configured")
        return
    if args.dry_run:
        print(yaml.safe_dump(declaration, sort_keys=False), end="")
        return
    mode = "--check" if args.check else "--apply"
    print(
        f"[ERROR] {mode} is not available yet; the declaration is valid",
        file=sys.stderr,
    )
    sys.exit(2)
