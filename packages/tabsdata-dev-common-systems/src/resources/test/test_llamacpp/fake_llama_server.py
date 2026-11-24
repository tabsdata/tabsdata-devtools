#
# Copyright 2026 Tabsdata Inc.
#

"""A stand-in for llama-server: answers ``GET /health`` with 503 for its first
LOADING requests (the model loading), then 200, on ``--port``."""

import http.server
import sys

LOADING = 2


def main() -> None:
    port = int(sys.argv[sys.argv.index("--port") + 1])
    asked = {"n": 0}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            asked["n"] += 1
            ready = asked["n"] > LOADING
            body = b'{"status":"ok"}' if ready else b'{"error":"loading"}'
            self.send_response(200 if ready else 503)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            print("fake llama-server:", *args, flush=True)

    http.server.HTTPServer(("127.0.0.1", port), Handler).serve_forever()


if __name__ == "__main__":
    main()
