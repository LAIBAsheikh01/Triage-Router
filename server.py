"""Backend: REST API + static file server. Standard library only.

    python server.py                 -> http://127.0.0.1:8000
    python server.py --port 9000 --no-browser
"""
import argparse
import json
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from triage.service import TriageService

STATIC_DIR = Path(__file__).resolve().parent / "static"
STATIC_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "application/javascript; charset=utf-8"),
}
MAX_BODY = 10_000


def make_server(host: str, port: int, service: TriageService) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        server_version = "TriageRouter/1.0"

        POST_ROUTES = {
            "/api/register": service.register,
            "/api/tick": service.tick,
            "/api/escalate": service.escalate,
            "/api/corridor": service.corridor,
        }

        # ------------------------------------------------------ helpers
        def _send(self, status: int, body: bytes, ctype: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, status: int, payload) -> None:
            self._send(status, json.dumps(payload).encode(), "application/json")

        def _error(self, status: int, message: str) -> None:
            self._json(status, {"error": message})

        def log_message(self, fmt, *args):      # quieter console
            if "/api/state" not in (args[0] if args else ""):
                super().log_message(fmt, *args)

        # ----------------------------------------------------------- GET
        def do_GET(self):
            url = urlparse(self.path)
            query = parse_qs(url.query)
            try:
                if url.path in STATIC_FILES:
                    name, ctype = STATIC_FILES[url.path]
                    self._send(200, (STATIC_DIR / name).read_bytes(), ctype)
                elif url.path == "/api/state":
                    self._json(200, service.snapshot())
                elif url.path == "/api/suggest":
                    self._json(200, service.suggest(query.get("q", [""])[0]))
                elif url.path == "/api/assess":
                    age = int(query.get("age", ["30"])[0] or 30)
                    text = query.get("complaint", [""])[0]
                    self._json(200, service.assess(age, text, query.get("infectious", ["0"])[0] == "1"))
                else:
                    self._error(404, "not found")
            except ValueError as exc:
                self._error(400, str(exc))
            except Exception as exc:                          # pragma: no cover
                self._error(500, f"server error: {exc}")

        # ---------------------------------------------------------- POST
        def do_POST(self):
            path = urlparse(self.path).path
            try:
                length = int(self.headers.get("Content-Length") or 0)
                if length > MAX_BODY:
                    return self._error(413, "request too large")
                raw = self.rfile.read(length) if length else b"{}"
                data = json.loads(raw or b"{}")
                if not isinstance(data, dict):
                    raise ValueError("JSON object expected")
                if path in self.POST_ROUTES:
                    self._json(200, self.POST_ROUTES[path](data))
                elif path == "/api/undo":
                    self._json(200, service.undo())
                elif path == "/api/demo":
                    self._json(200, service.load_demo())
                elif path == "/api/reset":
                    self._json(200, service.reset())
                else:
                    self._error(404, "not found")
            except json.JSONDecodeError:
                self._error(400, "invalid JSON")
            except ValueError as exc:
                self._error(400, str(exc))
            except Exception as exc:                          # pragma: no cover
                self._error(500, f"server error: {exc}")

    return ThreadingHTTPServer((host, port), Handler)


def main() -> None:
    parser = argparse.ArgumentParser(description="Emergency Triage and Ward Router")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    server = make_server(args.host, args.port, TriageService())
    url = f"http://{args.host}:{args.port}"
    print(f"Triage Router running at {url}   (Ctrl+C to stop)")
    if not args.no_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
