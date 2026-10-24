"""texgraph command line: parse | serve | demo | export | report | list | forget (CONTRACT.md §6, §10)."""
from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

from . import SAMPLE_BOOK, __version__
from .cache import book_info, cache_root, cached_books, ensure_parsed, forget, summary_lines
from .parser import BookError

MATH_CHOICES = ["chtml", "svg", "client", "none", "auto"]


def _book_path(arg: str) -> Path:
    p = Path(arg).expanduser()
    if not p.exists():
        raise BookError(f"no such file or directory: {arg}")
    if p.is_file() and p.suffix.lower() != ".tex":
        raise BookError(f"{arg} is not a .tex file; pass a book directory or its main .tex file")
    return p


def _out(args) -> Path | None:
    return Path(args.out).expanduser() if getattr(args, "out", None) else None


def _config(args) -> Path | None:
    if not getattr(args, "config", None):
        return None
    p = Path(args.config).expanduser()
    if not p.is_file():
        raise BookError(f"config file not found: {args.config}")
    return p


def _cmd_parse(args) -> int:
    res = ensure_parsed(_book_path(args.book), force=args.force, out_dir=_out(args), output=args.math,
                        config=_config(args))
    if not res.reparsed:
        print(f"up to date: {res.out_dir} (use --force to re-parse)")
        report = json.loads((res.out_dir / "report.json").read_text())
        timings = None
    else:
        print(f"parsed into {res.out_dir}")
        report, timings = res.parsed.report, res.parsed.timings
    print("\n".join(summary_lines(report, timings)))
    return 0


def _notice(args) -> str:
    if not getattr(args, "notice_file", None):
        return ""
    p = Path(args.notice_file).expanduser()
    if not p.is_file():
        raise BookError(f"notice file not found: {args.notice_file}")
    return p.read_text(encoding="utf-8")


def _serve(args, book: Path | None) -> int:
    from .server import serve
    return serve(book, port=args.port, open_browser=not args.no_open, force=args.force,
                 out_dir=_out(args), output=args.math, host=args.host, config=_config(args),
                 notice_html=_notice(args))


def _cmd_export(args) -> int:
    from .export import book_site, export, load_manifest
    if bool(args.manifest) == bool(args.book):
        raise BookError("export: pass either BOOK or --manifest FILE")
    if args.manifest:
        if args.config or args.notice_file or args.title:
            raise BookError("export: --config/--notice-file/--title are for BOOK; put them in the manifest")
        m = Path(args.manifest).expanduser()
        if not m.is_file():
            raise BookError(f"manifest not found: {args.manifest}")
        site, single = load_manifest(m), args.single
    else:
        site, single = book_site(_book_path(args.book), _config(args), _notice(args), args.title), True
    return export(site, Path(args.out).expanduser(), single=single, force=args.force, output=args.math)


def _cmd_serve(args) -> int:
    return _serve(args, _book_path(args.book) if args.book else None)


def _cmd_demo(args) -> int:
    if not SAMPLE_BOOK.is_dir():
        raise BookError(f"sample book not found at {SAMPLE_BOOK} (broken install?)")
    return _serve(args, SAMPLE_BOOK)


def _cmd_report(args) -> int:
    res = ensure_parsed(_book_path(args.book))
    report = json.loads((res.out_dir / "report.json").read_text())
    print("\n".join(summary_lines(report, limit=args.limit)))
    return 0


def _cmd_list(args) -> int:
    rows = []
    for d in cached_books():
        b = book_info(d)
        nodes = b["counts"]["nodes"]
        flags = ("  (stale)" if b["stale"] else "") + ("" if b["exists"] else "  (source missing)")
        rows.append(f"{b['name']:24} {nodes if nodes is not None else '?'!s:>5} nodes  "
                    f"parsed {b['parsed_at'] or '?'}{flags}  {b['path']}")
    print("\n".join(rows) if rows else f"no cached books in {cache_root()}")
    return 0


def _cmd_forget(args) -> int:
    try:
        d = forget(args.name)
    except KeyError:
        names = ", ".join(d.name for d in cached_books()) or "none"
        print(f"texgraph: no cached book named {args.name!r} (cached: {names})", file=sys.stderr)
        return 1
    print(f"removed {d} (the book's sources were not touched)")
    return 0


def _math_arg(sp) -> None:
    sp.add_argument("--math", choices=MATH_CHOICES, default="chtml",
                    help="math rendering: chtml (default; pre-rendered with node), svg, client (typeset in "
                         "the browser), none (TeX source), auto (SVG unless book.html exceeds ~15 MB). "
                         "chtml/svg fall back to client when node is missing")
    sp.add_argument("--config", metavar="PATH",
                    help="texgraph.toml to use (default: <book>/texgraph.toml, then "
                         "~/.texgraph/<book>/config.toml)")


def _serve_args(sp) -> None:
    sp.add_argument("--port", type=int, default=9000, help="port (default 9000)")
    sp.add_argument("--host", default="127.0.0.1",
                    help="address to bind (default 127.0.0.1; 0.0.0.0 exposes the books to your network)")
    sp.add_argument("--no-open", action="store_true", help="do not open a browser")
    sp.add_argument("--force", action="store_true", help="re-parse even if up to date")
    _math_arg(sp)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="texgraph", description="Theorem dependency explorer for LaTeX books")
    p.add_argument("--version", action="version", version=f"texgraph {__version__}")
    p.add_argument("-v", "--verbose", action="store_true", help="debug logging, one line per HTTP request")
    sub = p.add_subparsers(dest="cmd", required=True, metavar="COMMAND")
    sp = sub.add_parser("parse", help="parse a book into the cache")
    sp.add_argument("book", help="book directory or main .tex file")
    sp.add_argument("--force", action="store_true", help="re-parse even if up to date")
    sp.add_argument("--out", help="output directory (default ~/.texgraph/<book>/)")
    _math_arg(sp)
    sp.set_defaults(func=_cmd_parse)
    sp = sub.add_parser("serve", help="serve a book (parsing it if stale), or the library of cached books")
    sp.add_argument("book", nargs="?", help="book directory or main .tex file; omit for the library")
    sp.add_argument("--out", help="cache directory to parse into and serve from (default ~/.texgraph/<book>/)")
    sp.add_argument("--notice-file", metavar="FILE", help="HTML shown in the library footer (/api/site)")
    _serve_args(sp)
    sp.set_defaults(func=_cmd_serve)
    sp = sub.add_parser("demo", help="parse and serve the bundled sample book")
    _serve_args(sp)
    sp.set_defaults(func=_cmd_demo, out=None)
    sp = sub.add_parser("export", help="write a static site (e.g. for GitHub Pages) of a book or a library")
    sp.add_argument("book", nargs="?", help="book directory or main .tex file (or use --manifest)")
    sp.add_argument("--manifest", metavar="FILE", help="site.toml listing the books (see demo/site.toml)")
    sp.add_argument("--out", required=True, help="output directory (emptied first if it holds an export)")
    sp.add_argument("--force", action="store_true", help="re-parse every book even if up to date")
    sp.add_argument("--single", action="store_true",
                    help="one-book layout (data/ at the root) for a manifest with a single book")
    sp.add_argument("--notice-file", metavar="FILE", help="HTML footer for the library page (BOOK only)")
    sp.add_argument("--title", help="site and book title (BOOK only; default: the book's \\title)")
    _math_arg(sp)
    sp.set_defaults(func=_cmd_export)
    sp = sub.add_parser("report", help="print the parse report summary")
    sp.add_argument("book")
    sp.add_argument("--limit", type=int, default=50)
    sp.set_defaults(func=_cmd_report)
    sp = sub.add_parser("list", help="list cached books")
    sp.set_defaults(func=_cmd_list)
    sp = sub.add_parser("forget", help="delete a book's cache (see `texgraph list` for names)")
    sp.add_argument("name", help="cache name as shown by `texgraph list`")
    sp.set_defaults(func=_cmd_forget)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.WARNING,
                        format="%(levelname)s %(name)s: %(message)s")
    try:
        return args.func(args)
    except BookError as exc:
        print(f"texgraph: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
