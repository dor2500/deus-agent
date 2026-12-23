"""What differs between Windows and macOS.

native/windows and native/mac hold the same modules with the same functions, and
the right folder is chosen here. Everything else in DEUS is shared.
"""

import sys
from importlib import import_module

MAC = sys.platform == "darwin"
_FOLDER = "native.mac" if MAC else "native.windows"

apps = import_module(f"{_FOLDER}.apps")
hands = import_module(f"{_FOLDER}.hands")
eyes = import_module(f"{_FOLDER}.eyes")
secrets = import_module(f"{_FOLDER}.secrets")
status = import_module(f"{_FOLDER}.status")
tray = import_module(f"{_FOLDER}.tray")
voice = import_module(f"{_FOLDER}.voice")
window = import_module(f"{_FOLDER}.window")
