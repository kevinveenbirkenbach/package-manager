from __future__ import annotations

import random
import unittest

from tests.fuzz.version_properties import fuzz_one_input

TOKENS = ["0", "1", "42", "007", "٣", "²", ".", "-", "_", "+", "/", "v", " ", "\n"]
PREFIXES = ["", "v", " v", "-", "/nix/store/abc-pkg-", "/nix/store/x-"]
SUFFIXES = ["", " ", "/", "-rc1", "+git", "\n"]
ROUNDS = 3000


def shaped(rng: random.Random) -> str:
    parts = [str(rng.randint(-2, 10**6)) for _ in range(rng.randint(1, 4))]
    return rng.choice(PREFIXES) + ".".join(parts) + rng.choice(SUFFIXES)


def tokens(rng: random.Random) -> str:
    return "".join(rng.choices(TOKENS, k=rng.randint(0, 12)))


class TestVersionFuzzProperties(unittest.TestCase):
    def test_seeded_inputs_hold_every_version_property(self) -> None:
        rng = random.Random(0)
        for _ in range(ROUNDS):
            fuzz_one_input(shaped(rng).encode())
            fuzz_one_input(tokens(rng).encode())
            fuzz_one_input(rng.randbytes(rng.randint(0, 48)))


if __name__ == "__main__":
    unittest.main()
