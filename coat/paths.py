"""User data lives outside the installed package on every platform."""

import os
from pathlib import Path
import sys


def data_directory():
    if value := os.environ.get("COAT_DATA_DIR"):
        return Path(value).expanduser().resolve()
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local")) / "COAT"
    if sys.platform == "darwin":
        return Path.home() / "Library/Application Support/COAT"
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "coat"


def web_directory():
    return Path(__file__).resolve().parent / "web"
