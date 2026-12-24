"""Loopback-only static server for the bundled ui/ and assets/ folders."""

import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


# Only DEUS's own files run in its window. pywebview builds the Python bridge with
# "new Function" and adds inline styles, so these two stay allowed.
_POLICY = ("default-src 'self'; script-src 'self' 'unsafe-eval'; style-src 'self' 'unsafe-inline'; "
           "object-src 'none'; frame-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")


class _Handler(SimpleHTTPRequestHandler):
    # Explicit types: Windows registry settings can mislabel .js files.
    extensions_map = {
        ".html": "text/html; charset=utf-8",
        ".css": "text/css; charset=utf-8",
        ".js": "text/javascript; charset=utf-8",
        ".png": "image/png",
        ".webp": "image/webp",
        ".ico": "image/x-icon",
        ".ttf": "font/ttf",
        ".txt": "text/plain; charset=utf-8",
        "": "application/octet-stream",
    }

    def do_GET(self):
        # A site whose name was pointed at this computer sends its own name here.
        if self.headers.get("Host") != f"127.0.0.1:{self.server.server_address[1]}":
            self.send_error(403)
            return
        if not self.path.startswith(("/ui/", "/assets/")) or ".." in self.path:
            self.send_error(404)
            return
        super().do_GET()

    def list_directory(self, path):
        self.send_error(404)

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", _POLICY)
        self.send_header("X-Content-Type-Options", "nosniff")
        super().end_headers()

    def log_message(self, *_args):
        # A windowed executable has no stderr to write to.
        pass


def serve(root: Path, port: int = 0) -> str:
    """Start the server in the background and return its base URL."""
    server = ThreadingHTTPServer(("127.0.0.1", port), partial(_Handler, directory=str(root)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{server.server_address[1]}"
