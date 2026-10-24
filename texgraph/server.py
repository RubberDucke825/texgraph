"""Local server (CONTRACT §2, §10).

Single-book mode (`texgraph serve <book>`): `/` is the app, `/data/*` that book's cache dir.
Library mode (`texgraph serve`): `/` is the app, which shows the library because `/data/graph.json` 404s.
Both modes: `/library` (app), `/book/<name>/` (app, SPA fallback), `/book/<name>/data/*`, `/api/books`
(entry urls relative to the site root: `book/<name>/`), `/api/site`, `/api/status[?book=<name>]`, and
`/book/<name>/api/{books,site,status}` (the app resolves `api/` relative to its page, as in a static
export). `/data/fonts/*` falls back to the shipped MathJax fonts.
"""
from __future__ import annotations

import errno
import json
import logging
import mimetypes
import sys
import threading
import webbrowser
from dataclasses import dataclass
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlsplit

from . import FRONTEND_DIST, __version__
from .cache import (
    book_dir,
    book_info,
    cache_root,
    cached_books,
    ensure_parsed,
    is_stale,
    read_meta,
    summary_lines,
)
from .parser.build import PARSER_VERSION
from .prerender import fonts_dir

log = logging.getLogger(__name__)

TYPES = {".html": "text/html; charset=utf-8", ".json": "application/json; charset=utf-8",
         ".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".mjs": "text/javascript; charset=utf-8", ".svg": "image/svg+xml",
         ".woff": "font/woff", ".woff2": "font/woff2", ".ttf": "font/ttf", ".otf": "font/otf",
         ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif",
         ".webp": "image/webp", ".pdf": "application/pdf", ".map": "application/json",
         ".ico": "image/x-icon", ".txt": "text/plain; charset=utf-8", ".wasm": "application/wasm"}
NO_CACHE = "no-cache"
IMMUTABLE = "public, max-age=31536000, immutable"   # Vite's hashed /assets/ files
LOOPBACK = {"127.0.0.1", "localhost", "::1"}


def _content_type(path: Path) -> str:
    return TYPES.get(path.suffix.lower()) or mimetypes.guess_type(path.name)[0] or "application/octet-stream"


def _inside(base: Path | None, rel: str) -> Path | None:
    """base/rel if it is a file inside base (no traversal, symlinks resolved), else None."""
    if base is None or "\0" in rel:
        return None
    p = (base / rel).resolve()
    try:
        p.relative_to(base.resolve())
    except ValueError:
        return None
    return p if p.is_file() else None


@dataclass
class Target:
    name: str
    source: Path          # the book directory (or main .tex) that the cache was parsed from
    out_dir: Path
    config: Path | None = None   # explicit --config (primary book only); None = auto-search


class App:
    """book/out_dir are the primary book (single-book mode); both None for library mode."""

    def __init__(self, book: Path | None, out_dir: Path | None, dist: Path, output: str = "chtml",
                 config: Path | None = None, notice_html: str = ""):
        self.primary = (Target(out_dir.name, book, out_dir, config)
                        if book is not None and out_dir is not None else None)
        self.notice_html = notice_html
        self.output = output
        self.dist = dist
        self._locks: dict[Path, threading.Lock] = {}
        self._locks_guard = threading.Lock()

    # kept for callers that predate library mode
    @property
    def book(self) -> Path | None:
        return self.primary.source if self.primary else None

    @property
    def out_dir(self) -> Path | None:
        return self.primary.out_dir if self.primary else None

    def target(self, name: str | None) -> Target | None:
        if name is None:
            return self.primary
        if self.primary is not None and name == self.primary.name:
            return self.primary
        d = book_dir(name)
        if d is None:
            return None
        path = (read_meta(d) or {}).get("path")
        return Target(name, Path(path), d) if path else None

    def _lock(self, out_dir: Path) -> threading.Lock:
        with self._locks_guard:
            return self._locks.setdefault(out_dir.resolve(), threading.Lock())

    def status(self, name: str | None = None) -> dict | None:
        """mtime check + re-parse if stale. None if `name` is unknown."""
        t = self.target(name)
        if t is None:
            if name is not None:
                return None
            return {"book": None, "library": True, "parsed_at": None, "stale": False, "reparsed": False,
                    "server_parser_version": PARSER_VERSION}
        with self._lock(t.out_dir):   # single flight per book: concurrent requests wait for one re-parse
            reparsed = False
            exists = t.source.exists()
            if exists and is_stale(t.out_dir):
                res = ensure_parsed(t.source, out_dir=t.out_dir, output=self.output, config=t.config)
                reparsed = res.reparsed
                if res.parsed is not None:
                    print("re-parsed:\n" + "\n".join(summary_lines(res.parsed.report, res.parsed.timings, 5)),
                          flush=True)
            meta = read_meta(t.out_dir) or {}
            return {"book": meta.get("book", t.name), "name": t.name, "parsed_at": meta.get("parsed_at"),
                    "stale": is_stale(t.out_dir), "reparsed": reparsed, "exists": exists,
                    "parser_version": meta.get("parser_version"), "server_parser_version": PARSER_VERSION}

    def site(self) -> dict:
        """/api/site: what a static export writes to api/site (title, footer notice, generator)."""
        title = ""
        if self.primary is not None:
            title = book_info(self.primary.out_dir, self.primary.name).get("title", "")
        now = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
        return {"title": title or "texgraph", "notice_html": self.notice_html, "generated_at": now,
                "generator": f"texgraph {__version__}"}

    def books(self) -> list[dict]:
        out = []
        seen = set()
        for d in cached_books():
            info = book_info(d)
            info["current"] = self.primary is not None and d.resolve() == self.primary.out_dir.resolve()
            out.append(info)
            seen.add(d.name)
        if self.primary is not None and self.primary.name not in seen:   # --out outside the cache root
            info = book_info(self.primary.out_dir, self.primary.name)
            info["current"] = True
            out.append(info)
        return out


def make_handler(app: App):
    class Handler(BaseHTTPRequestHandler):
        server_version = "texgraph"
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):
            log.info("%s %s", self.address_string(), fmt % args)

        def _send(self, status: int, body: bytes, ctype: str, cache: str = NO_CACHE,
                  extra: dict[str, str] | None = None) -> None:
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", cache)
            self.send_header("X-Content-Type-Options", "nosniff")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            if self.command != "HEAD":
                try:
                    self.wfile.write(body)
                except (BrokenPipeError, ConnectionResetError):
                    pass   # client went away

        def _json(self, status: int, obj) -> None:
            self._send(status, json.dumps(obj, ensure_ascii=False).encode(), TYPES[".json"])

        def _error(self, status: int, message: str, **extra) -> None:
            self._json(status, {"error": message, "status": int(status), "path": self.path, **extra})

        def _file(self, path: Path, cache: str = NO_CACHE) -> None:
            self._send(HTTPStatus.OK, path.read_bytes(), _content_type(path), cache)

        def _redirect(self, location: str) -> None:
            self._send(HTTPStatus.FOUND, b"", TYPES[".txt"], extra={"Location": location})

        def do_HEAD(self):
            self.do_GET()

        def _method_not_allowed(self):
            self._send(HTTPStatus.METHOD_NOT_ALLOWED,
                       json.dumps({"error": "method not allowed", "status": 405}).encode(), TYPES[".json"],
                       extra={"Allow": "GET, HEAD"})

        do_POST = do_PUT = do_DELETE = do_PATCH = do_OPTIONS = _method_not_allowed

        def do_GET(self):
            try:
                self._route()
            except Exception:   # never leave the client hanging or send an HTML traceback page
                log.exception("error serving %s", self.path)
                self._error(HTTPStatus.INTERNAL_SERVER_ERROR, "internal error (run with -v for details)")

        def _route(self):
            split = urlsplit(self.path)
            path = unquote(split.path)
            query = parse_qs(split.query)
            if path in ("/api/status", "/api/books", "/api/site"):
                return self._api(path[len("/api/"):], query.get("book", [None])[0])
            if path.startswith("/api/"):
                return self._error(HTTPStatus.NOT_FOUND, "not found")
            if path.startswith("/data/"):
                return self._data(app.primary, path[len("/data/"):])
            if path == "/book" or path.startswith("/book/"):
                name, sep, rest = path[len("/book/"):].partition("/")
                t = app.target(name) if name else None
                if t is None:
                    return self._error(HTTPStatus.NOT_FOUND, f"unknown book: {name}" if name else "no book name")
                if not sep:   # /book/<name> -> /book/<name>/ so the app's relative ./assets resolve
                    q = f"?{split.query}" if split.query else ""
                    return self._redirect(f"/book/{quote(name)}/{q}")
                if rest.startswith("data/"):
                    return self._data(t, rest[len("data/"):])
                if rest in ("api/status", "api/books", "api/site"):
                    return self._api(rest[len("api/"):], name)
                if rest.startswith("api/"):
                    return self._error(HTTPStatus.NOT_FOUND, "not found")
                return self._app(rest)
            return self._app(path.lstrip("/"))

        def _api(self, what: str, name: str | None):
            if what == "books":
                return self._json(HTTPStatus.OK, app.books())
            if what == "site":
                return self._json(HTTPStatus.OK, app.site())
            try:   # status
                st = app.status(name)
            except Exception as exc:   # report parse failures to the client instead of hanging
                log.exception("re-parse failed")
                return self._error(HTTPStatus.INTERNAL_SERVER_ERROR, f"re-parse failed: {exc}")
            if st is None:
                return self._error(HTTPStatus.NOT_FOUND, f"unknown book: {name}")
            return self._json(HTTPStatus.OK, st)

        def _data(self, t: Target | None, rel: str):
            f = _inside(t.out_dir, rel) if t is not None else None
            if f is None and rel.startswith("fonts/"):
                f = _inside(fonts_dir(), rel[len("fonts/"):])
            if f is None:
                return self._error(HTTPStatus.NOT_FOUND, "not found")
            return self._file(f)

        def _app(self, rel: str):
            """Static file from the built frontend, else index.html for extension-less routes."""
            if not app.dist.is_dir():
                return self._error(HTTPStatus.NOT_FOUND,
                                   "frontend not built: run `cd frontend && npm run build`")
            f = _inside(app.dist, rel or "index.html")
            if f is not None:
                return self._file(f, IMMUTABLE if rel.startswith("assets/") else NO_CACHE)
            index = app.dist / "index.html"
            if "." not in rel.rsplit("/", 1)[-1] and index.is_file():
                return self._file(index)
            return self._error(HTTPStatus.NOT_FOUND, "not found")

    return Handler


def make_server(app: App, host: str = "127.0.0.1", port: int = 9000) -> ThreadingHTTPServer:
    httpd = ThreadingHTTPServer((host, port), make_handler(app))
    httpd.daemon_threads = True
    return httpd


def serve(book: Path | None, port: int = 9000, open_browser: bool = True, force: bool = False,
          dist: Path = FRONTEND_DIST, out_dir: Path | None = None, output: str = "chtml",
          host: str = "127.0.0.1", config: Path | None = None, notice_html: str = "") -> int:
    """Serve one book (plus the library), or only the library when `book` is None."""
    if book is not None:
        res = ensure_parsed(book, force=force, out_dir=out_dir, output=output, config=config)
        if res.parsed is not None:
            print("\n".join(summary_lines(res.parsed.report, res.parsed.timings, 10)))
        app = App(book, res.out_dir, dist, output, config, notice_html)
        what = res.out_dir.name
    else:
        app = App(None, None, dist, output, notice_html=notice_html)
        n = len(cached_books())
        what = f"library ({n} cached book{'s' if n != 1 else ''} in {cache_root()})"
    if not dist.is_dir():
        print(f"built frontend not found at {dist}: run `cd frontend && npm run build`. "
              "Serving /data and /api only.", file=sys.stderr)
    if host not in LOOPBACK:
        print(f"warning: listening on {host}: anyone on your network can read the served books "
              "(and their source paths via /api/books)", file=sys.stderr)
    try:
        httpd = make_server(app, host, port)
    except OSError as exc:
        if exc.errno == errno.EADDRINUSE:
            print(f"texgraph: port {port} is already in use; pick another with --port", file=sys.stderr)
            return 1
        raise
    shown = "127.0.0.1" if host in ("0.0.0.0", "") else host
    url = f"http://{shown}:{httpd.server_address[1]}/"
    print(f"texgraph serving {what} at {url} (Ctrl-C to stop)", flush=True)
    if open_browser:
        threading.Timer(0.3, webbrowser.open, args=(url,)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
    return 0
