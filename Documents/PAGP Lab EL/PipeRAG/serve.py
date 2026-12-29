"""Serve the static dashboard. Run from the PipeRAG directory."""
from __future__ import annotations

import argparse
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from pathlib import Path


class Handler(SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, fmt, *args):
        print(self.address_string(), "-", fmt % args)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8080)
    args = parser.parse_args()
    root = Path(__file__).resolve().parent / "frontend"
    Handler.directory = str(root)

    class Bound(Handler):
        def __init__(self, *a, **k):
            super().__init__(*a, directory=str(root), **k)

    httpd = ThreadingHTTPServer(("127.0.0.1", args.port), Bound)
    print(f"PipeRAG dashboard: http://127.0.0.1:{args.port}/", flush=True)
    print("Research views use local JSON only. Playground needs a Kaggle ngrok URL.", flush=True)
    httpd.serve_forever()


if __name__ == "__main__":
    main()
