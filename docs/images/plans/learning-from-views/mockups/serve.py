"""Serve the repo root for the mockups, with /ui/ mapped to src/ui/ (where tokens.css loads the Inter fonts from)."""
import http.server
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), *[".."] * 5))


class H(http.server.SimpleHTTPRequestHandler):
    def translate_path(self, path):
        if path.startswith("/ui/"):
            path = "/src" + path
        return super().translate_path(path)

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    os.chdir(ROOT)
    http.server.ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1]) if len(sys.argv) > 1 else 8765), H).serve_forever()
