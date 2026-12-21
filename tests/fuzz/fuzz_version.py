from __future__ import annotations

import sys

import atheris

with atheris.instrument_imports():
    from tests.fuzz.version_properties import fuzz_one_input


def main() -> None:
    atheris.Setup(sys.argv, fuzz_one_input)
    atheris.Fuzz()


if __name__ == "__main__":
    main()
