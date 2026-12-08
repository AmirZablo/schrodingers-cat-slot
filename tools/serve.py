"""Serve web/ locally for development:  python3 tools/serve.py [port]

Like `python3 -m http.server`, but tells the browser never to cache, so a reload
always runs the newest JavaScript modules and Python bundle."""
import functools
import http.server
import sys
from pathlib import Path


class NoCache(http.server.SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    web = Path(__file__).resolve().parent.parent / "web"
    handler = functools.partial(NoCache, directory=str(web))
    http.server.ThreadingHTTPServer(("127.0.0.1", port), handler).serve_forever()
