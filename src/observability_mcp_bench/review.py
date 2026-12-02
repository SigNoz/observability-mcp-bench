"""Serves a page from `report --html` on this machine and keeps the reviewer's notes in a JSON
file beside it, so notes written in the page land on disk for whoever acts on them.

The page owns the notes' shape (one entry per question, rubric check, judge verdict, session or
answer passage); the server checks only the envelope, and refuses a save made from an older
revision, so two tabs can't silently overwrite each other."""

from __future__ import annotations

import json
import os
import tempfile
import threading
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

FORMAT = "observability-mcp-bench/review/1"
MAX_BODY = 32 * 1024 * 1024


def notes_path(report: Path) -> Path:
    """Where a report's notes go by default: `report.html` keeps `report.review.json`."""
    return report.with_name(f"{report.stem}.review.json")


def _checked(doc: Any) -> dict[str, Any]:
    if not isinstance(doc, dict) or doc.get("format") != FORMAT:
        raise ValueError(f"not a review file: its format must be {FORMAT}")
    if not isinstance(doc.get("notes"), dict):
        raise ValueError("a review file's notes must be an object")
    if type(doc.get("revision")) is not int:
        raise ValueError("a review file's revision must be an integer")
    return doc


def load(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"format": FORMAT, "revision": 0, "notes": {}}
    return _checked(json.loads(path.read_text()))


def _write(path: Path, doc: dict[str, Any]) -> None:
    # mkstemp creates the file mode 600; notes quote answers, so they stay as private as the report.
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(handle, "w") as out:
            json.dump(doc, out, ensure_ascii=False, indent=1)
            out.write("\n")
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


class Notes:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.Lock()
        load(path)

    def get(self) -> dict[str, Any]:
        with self._lock:
            return load(self.path)

    def put(self, doc: Any) -> tuple[bool, dict[str, Any]]:
        """Save `doc` if it was edited from the current revision; otherwise return the current
        file unchanged."""
        _checked(doc)
        with self._lock:
            current = load(self.path)
            if doc["revision"] != current["revision"]:
                return False, current
            saved = {
                **doc,
                "revision": current["revision"] + 1,
                "saved_at": datetime.now(UTC).isoformat(timespec="seconds"),
            }
            _write(self.path, saved)
            return True, saved


REFUSED = {"error": "open the page at the address the review command printed"}


def server(report: Path, notes: Path, port: int = 0) -> ThreadingHTTPServer:
    """A server on 127.0.0.1 for one report: `/` is the page, `/review` its notes (GET, PUT)."""
    store = Notes(notes)
    hosts: set[str] = set()

    class Handler(BaseHTTPRequestHandler):
        server_version = "observability-mcp-bench-review"

        def log_message(self, format: str, *args: Any) -> None:
            pass

        def _allowed(self) -> bool:
            # A Host check stops DNS rebinding, and an Origin check stops other sites' pages,
            # from reading the report or writing notes through the reviewer's browser.
            origin = self.headers.get("Origin")
            return self.headers.get("Host") in hosts and (
                origin is None or origin.removeprefix("http://") in hosts
            )

        def _send(self, status: int, body: bytes, kind: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Review-File", notes.name)
            self.end_headers()
            self.wfile.write(body)

        def _json(self, status: int, doc: dict[str, Any]) -> None:
            self._send(status, json.dumps(doc, ensure_ascii=False).encode(), "application/json")

        def do_GET(self) -> None:
            path = self.path.split("?", 1)[0]
            if not self._allowed():
                self._json(403, REFUSED)
            elif path in ("/", "/index.html"):
                # Read on every request, so a regenerated report shows on reload.
                self._send(200, report.read_bytes(), "text/html; charset=utf-8")
            elif path == "/review":
                self._json(200, store.get())
            elif path == "/favicon.ico":
                self._send(204, b"", "image/x-icon")
            else:
                self._json(404, {"error": "not found"})

        def do_PUT(self) -> None:
            if not self._allowed():
                self._json(403, REFUSED)
                return
            if self.path != "/review":
                self._json(404, {"error": "not found"})
                return
            if self.headers.get_content_type() != "application/json":
                self._json(415, {"error": "send the notes as application/json"})
                return
            try:
                length = int(self.headers.get("Content-Length", ""))
            except ValueError:
                self._json(411, {"error": "send a Content-Length"})
                return
            if length > MAX_BODY:
                self._json(413, {"error": f"notes over {MAX_BODY} bytes"})
                return
            try:
                saved, doc = store.put(json.loads(self.rfile.read(length)))
            except ValueError as exc:
                self._json(400, {"error": str(exc)})
                return
            if not saved:
                self._json(409, doc)
                return
            self._json(200, {"revision": doc["revision"], "saved_at": doc["saved_at"]})

    httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    hosts.update(f"{name}:{httpd.server_address[1]}" for name in ("127.0.0.1", "localhost"))
    return httpd
