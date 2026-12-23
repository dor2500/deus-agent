"""Serves the interface to a normal browser at http://127.0.0.1:8791/ui/index.html."""

import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.server import serve  # noqa: E402

print(serve(ROOT, 8791) + "/ui/index.html", flush=True)
threading.Event().wait()
