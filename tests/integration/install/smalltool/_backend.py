from __future__ import annotations

import zipfile
from pathlib import Path

WHEEL = "smalltool-1.0-py3-none-any.whl"
INFO = {
    "METADATA": ("Metadata-Version: 2.1", "Name: smalltool", "Version: 1.0"),
    "WHEEL": ("Wheel-Version: 1.0", "Root-Is-Purelib: true", "Tag: py3-none-any"),
    "entry_points.txt": ("[console_scripts]", "smalltool = smalltool:main"),
    "RECORD": (),
}


def build_wheel(
    wheel_directory: str,
    config_settings: dict | None = None,
    metadata_directory: str | None = None,
) -> str:
    """
    Args:
        wheel_directory: where pip wants the wheel.
        config_settings: part of the interface of pip, not used.
        metadata_directory: part of the interface of pip, not used.

    Returns:
        The file name of the wheel, which was built without setuptools, because
        pip would load that from the web.
    """
    with zipfile.ZipFile(Path(wheel_directory, WHEEL), "w") as wheel:
        wheel.write("_smalltool.py", "smalltool.py")
        for name, lines in INFO.items():
            wheel.writestr(f"smalltool-1.0.dist-info/{name}", "\n".join(lines))
    return WHEEL
