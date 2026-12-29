"""Dropframe's single-user desktop server. Deliberately loopback-only."""
import argparse
import json
import mimetypes
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import engine

SITE = Path(__file__).resolve().parent / "docs"
DESTINATION = Path.home() / "Downloads" / "Dropframe"


class Downloads:
    def __init__(self, folder):
        self.folder = folder
        self.lock = threading.Lock()
        self.state = {"phase": "idle"}
        self.cancelled = threading.Event()
        self.worker = None

    def start(self, url, quality):
        url = engine.validate_url(url)
        if quality not in ("best", "1080", "720", "480", "audio"):
            raise ValueError("Unknown quality.")
        with self.lock:
            if self.worker and self.worker.is_alive():
                return False
            self.cancelled.clear()
            self.state = {"phase": "starting"}
            self.worker = threading.Thread(target=self.run, args=(url, quality), daemon=False)
            self.worker.start()
            return True

    def cancel(self):
        with self.lock:
            if self.worker and self.worker.is_alive():
                self.cancelled.set()

    def update(self, state):
        with self.lock:
            self.state = state

    def status(self):
        with self.lock:
            return self.state

    def run(self, url, quality):
        try:
            path = engine.download(url, quality, self.folder, self.update, self.cancelled)
        except Exception as error:
            if self.cancelled.is_set():
                self.update({"phase": "cancelled"})
                return
            message = "Couldn’t download this link. Check that it’s public and try another quality."
            if isinstance(error, (ValueError, RuntimeError)):
                message = str(error)
            elif isinstance(error, OSError):
                message = "Couldn’t save the file. Check your disk space and folder permissions."
            self.update({"phase": "error", "message": message})
        else:
            self.update({"phase": "done", "title": path.name, "folder": str(path.parent)})


class Handler(BaseHTTPRequestHandler):
    def send_content(self, code, data, mime="application/json"):
        self.send_response(code)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(data)

    def reply(self, code, **payload):
        self.send_content(code, json.dumps(payload).encode())

    def same_host(self):
        return self.headers.get("Host") == self.server.host

    def do_GET(self):
        if not self.same_host():
            return self.reply(403)
        if self.path == "/api/status":
            return self.reply(200, **self.server.jobs.status())
        name = self.path.split("?", 1)[0].removeprefix("/") or "index.html"
        if not name.isascii() or not name.replace(".", "").replace("-", "").isalnum():
            return self.reply(404)
        asset = SITE / name
        if not asset.is_file() or asset.is_symlink():
            return self.reply(404)
        data = asset.read_bytes()
        if name == "index.html":
            data = data.replace(b'data-mode="web"', b'data-mode="desktop"')
        self.send_content(200, data, mimetypes.guess_type(name)[0] or "application/octet-stream")

    def do_POST(self):
        if (not self.same_host() or self.headers.get("Origin") != self.server.origin
                or self.headers.get_content_type() != "application/json"):
            return self.reply(403)
        try:
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size <= 16384:
                return self.reply(413)
            body = json.loads(self.rfile.read(size))
            if not isinstance(body, dict):
                return self.reply(400)
        except (ValueError, RecursionError):
            return self.reply(400)
        if self.path == "/api/cancel":
            self.server.jobs.cancel()
            return self.reply(200)
        if self.path != "/api/download":
            return self.reply(404)
        try:
            if not self.server.jobs.start(body.get("url"), body.get("quality")):
                return self.reply(409, message="A download is already running.")
        except ValueError as error:
            return self.reply(400, message=str(error))
        self.reply(202)

    def log_message(self, *args):
        pass  # Don't log links or poll requests.


def create_server(port=0, folder=DESTINATION):
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.host = f"127.0.0.1:{server.server_port}"
    server.origin = "http://" + server.host
    server.jobs = Downloads(folder)
    return server


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    with create_server(args.port) as server:
        print(f"Open Dropframe at {server.origin}\nFiles save to {DESTINATION}. "
              "Keep this window open. Press Ctrl+C to stop.", flush=True)
        if not args.no_browser:
            webbrowser.open(server.origin)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            server.jobs.cancel()


if __name__ == "__main__":
    main()
