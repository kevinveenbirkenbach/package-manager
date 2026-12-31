"""What nix prints when it fails, as nix 2.35 was seen to do it, once with curl 8.5."""

from __future__ import annotations

CACHE = "https://cache.nixos.org"
NARINFO = f"{CACHE}/hb1ybhy8nzfkvlrf4rs7yywla8l7s6md.narinfo"
PACKAGE = f"{CACHE}/nar/hb1ybhy8nzfkvlrf4rs7yywla8l7s6md.nar"
TIMEOUT = "Timeout was reached (28) Connection timed out after 15000 milliseconds"
EMPTY = "Server returned nothing (no headers, no data) (52) Empty reply from server"
PARTIAL = "HTTP error 200 (curl error: Transferred a partial file)"
NOT_FETCHED = """error: path '/nix/store/hb1y-x' is required, but there is no substituter \
that can build it
"""
NOT_BUILT = """error: Cannot build '/nix/store/cddj-x.drv'.
       Reason: builder failed with exit code 1.
       Last 1 log lines:
       > error: unable to download '{url}': {timeout}
"""


def unable(url: str, reason: str) -> str:
    return f"error: unable to download '{url}': {reason}\n"


def _in_vain(url: str, reason: str) -> str:
    """
    Returns:
        What nix prints when a package that a cache has does not arrive.
    """
    return (
        f"copying path '/nix/store/hb1y-x' from '{CACHE}'...\n"
        f"{unable(url, reason)}{NOT_FETCHED}"
        "error: some substitutes for the outputs of derivation "
        "'/nix/store/cddj-x.drv' failed (usually happens due to networking issues); "
        "try '--fallback' to build derivation from source\n"
    )


BROKEN_DOWNLOADS = {
    "no answer in time": unable(NARINFO, TIMEOUT),
    "no connection": unable(NARINFO, "Could not connect to server (7) refused"),
    "no connection with an older curl": unable(
        NARINFO, "Couldn't connect to server (7)"
    ),
    "an empty answer": unable(NARINFO, EMPTY),
    "half an answer": unable(NARINFO, PARTIAL),
    "a package that hangs": _in_vain(PACKAGE, TIMEOUT),
    "half a package": _in_vain(PACKAGE, PARTIAL),
    "an input of the flake": (
        "error:\n       \u2026 while fetching the input 'https://example.org/x.tar.gz'\n\n"
        "       error: Failed to open archive (Source threw exception: "
        f"{unable('https://example.org/x.tar.gz', TIMEOUT).strip()})\n"
    ),
}
LASTING_ERRORS = {
    "a failed build": NOT_BUILT.format(url=NARINFO, timeout=TIMEOUT),
    "a failed build after a cache that was given up": (
        f"warning: {unable(NARINFO, TIMEOUT).removeprefix('error: ')}"
        f"disabling binary cache '{CACHE}' for 60 seconds\n"
        f"{unable(PACKAGE, TIMEOUT)}{NOT_FETCHED}"
        "building '/nix/store/cddj-x.drv'...\n"
        f"{NOT_BUILT.format(url=NARINFO, timeout=TIMEOUT)}"
    ),
    "a full disk": "error: writing to file: No space left on device\n",
    "a file that is not there": unable(NARINFO, "HTTP error 404"),
    "a server with a wrong certificate": unable(
        NARINFO, "SSL peer certificate or SSH remote key was not OK (60) expired"
    ),
}
