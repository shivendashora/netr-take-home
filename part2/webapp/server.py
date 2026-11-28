#!/usr/bin/env python3
"""Serves the JSON API (webapp/api.py) and the built React page (frontend/dist).

    cd frontend && npm install && npm run build      # once, builds the page into frontend/dist
    python -m webapp                                  # then open http://127.0.0.1:8010

During frontend development run `npm run dev` in frontend/ instead; Vite forwards /api to this server.
Standard library only, except the ask-box, which needs the `anthropic` package and ANTHROPIC_API_KEY.
"""
import argparse
import json
import mimetypes
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from analytics.metrics import DEFAULT_DB, Metrics
from webapp import api

DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"
NOT_BUILT = ("The React page hasn't been built yet. Run:  cd frontend && npm install && npm run build\n"
             "The API is already up, e.g. /api/summary")


class App:
    """Keeps one Metrics instance and reloads it when the database changes (e.g. after a new crawl)."""

    def __init__(self, db):
        self.db, self.lock, self.m, self.mtime = db, threading.Lock(), None, None

    def metrics(self):
        mtime = os.path.getmtime(self.db)
        with self.lock:
            if self.m is None or mtime != self.mtime:
                self.m, self.mtime = Metrics(self.db), mtime
            return self.m


def make_handler(app):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *a):
            pass

        def send(self, code, body, ctype="application/json; charset=utf-8"):
            data = body.encode("utf-8") if isinstance(body, str) else body
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def send_json(self, code, obj):
            self.send(code, json.dumps(obj, default=str))

        def do_GET(self):
            url = urlparse(self.path)
            if url.path.startswith("/api/"):
                route = api.GET_ROUTES.get(url.path)
                if not route:
                    return self.send_json(404, {"error": "unknown endpoint", "endpoints": sorted(api.GET_ROUTES)})
                try:
                    q = {k: v[0] for k, v in parse_qs(url.query).items()}
                    out = route(app.metrics(), q)
                    return self.send_json(400 if "error" in out else 200, out)
                except Exception as e:               # report the problem instead of dropping the connection
                    return self.send_json(500, {"error": "%s: %s" % (type(e).__name__, e)})
            self.serve_static(url.path)

        def serve_static(self, path):
            """Files from frontend/dist; any other path gets index.html (single-page app)."""
            if not (DIST / "index.html").exists():
                return self.send(503, NOT_BUILT, "text/plain; charset=utf-8")
            target = (DIST / path.lstrip("/")).resolve()
            if not str(target).startswith(str(DIST)) or not target.is_file():
                target = DIST / "index.html"
            ctype = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
            self.send(200, target.read_bytes(), ctype)

        def do_POST(self):
            if urlparse(self.path).path != "/api/ask":
                return self.send_json(404, {"error": "unknown endpoint"})
            try:
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
                out = api.ask(app.metrics(), body)
                self.send_json(400 if out.get("error") == "empty question" else 200, out)
            except Exception as e:
                self.send_json(500, {"error": "%s: %s" % (type(e).__name__, e)})

    return Handler


def main():
    ap = argparse.ArgumentParser(prog="python -m webapp")
    ap.add_argument("--port", type=int, default=8010)
    ap.add_argument("--db", default=str(DEFAULT_DB))
    a = ap.parse_args()
    if not Path(a.db).exists():
        raise SystemExit("No crawl data at %s. Run: python -m crawler" % a.db)
    from quality import checks
    checks.main(a.db)                                # refresh coverage + trust checks before serving
    app = App(a.db)
    print("Morning page on http://127.0.0.1:%d  (API under /api, Ctrl+C to stop)" % a.port)
    if not (DIST / "index.html").exists():
        print("Note: the React page isn't built yet. Run: cd frontend && npm install && npm run build")
    ThreadingHTTPServer(("127.0.0.1", a.port), make_handler(app)).serve_forever()


if __name__ == "__main__":
    main()
