"""`texgraph export`: a static site (GitHub Pages) of one book or a library of books.

Layout (library):
    OUT/.nojekyll, index.html, assets/, mathjax-fonts/     the app (library page: no data/graph.json)
    OUT/api/books, OUT/api/site                            JSON, extensionless
    OUT/book/<name>/index.html, assets/, ...               the app again
    OUT/book/<name>/data/{graph.json, book.html, report.json, mathjax.css, fonts/, assets/}
    OUT/book/<name>/api/books, OUT/book/<name>/api/site    copies (the app resolves api/ relative to its page)
Single book: data/ and api/ at the root, no book/.

Books are parsed through the cache (`$TEXGRAPH_HOME/.export/<name>/`, hidden from the library), so a
re-export only re-parses books whose sources changed. Machine paths never reach the output: book
paths are written relative to the manifest (or the working directory).
"""
from __future__ import annotations

import json
import os
import re
import shutil
import time
import tomllib
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from . import FRONTEND_DIST, __version__
from .cache import book_info, cache_root, ensure_parsed, read_meta, valid_name
from .parser import BookError

DATA_FILES = ("graph.json", "book.html", "report.json", "mathjax.css")
DATA_DIRS = ("fonts", "assets")
_VAR = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")


@dataclass
class BookSpec:
    name: str
    path: Path               # book directory or main .tex
    shown_path: str          # what graph.json / api/books say instead of the absolute path
    config: Path | None = None
    title: str | None = None


@dataclass
class Site:
    title: str
    notice_html: str
    books: list[BookSpec]


def _expand(value: str, where: str) -> str:
    def sub(m: re.Match) -> str:
        if m.group(1) not in os.environ:
            raise BookError(f"{where}: environment variable {m.group(1)} is not set")
        return os.environ[m.group(1)]
    return _VAR.sub(sub, value)


def _shown(path: Path, base: Path) -> str:
    """`path` relative to `base` (posix) when it lies inside `base`, else its basename."""
    try:   # abspath, not resolve: a symlinked checkout keeps its in-repo name
        rel = Path(os.path.relpath(os.path.abspath(path.expanduser()), os.path.abspath(base)))
    except ValueError:
        return path.name
    return path.name if rel.parts[:1] == ("..",) else rel.as_posix()


def load_manifest(manifest: Path) -> Site:
    try:
        data = tomllib.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise BookError(f"{manifest}: {exc}") from None
    base = manifest.parent
    notice = ""
    if data.get("notice_file"):
        nf = base / _expand(str(data["notice_file"]), f"{manifest}: notice_file")
        if not nf.is_file():
            raise BookError(f"{manifest}: notice_file {nf} not found")
        notice = nf.read_text(encoding="utf-8")
    books: list[BookSpec] = []
    for k, b in enumerate(data.get("books", [])):
        where = f"{manifest}: books[{k}]"
        name = str(b.get("name", ""))
        if not valid_name(name):
            raise BookError(f"{where}: name {name!r} is not a valid book name")
        if any(x.name == name for x in books):
            raise BookError(f"{where}: duplicate name {name!r}")
        if "path" not in b:
            raise BookError(f"{where}: path is required")
        raw = str(b["path"])
        path = base / _expand(raw, where)
        # shown as written in the manifest; an absolute or ${VAR} path only by its basename
        shown = Path(raw).as_posix() if "${" not in raw and not Path(raw).is_absolute() else path.name
        config = base / _expand(str(b["config"]), where) if b.get("config") else None
        if config is not None and not config.is_file():
            raise BookError(f"{where}: config {config} not found")
        books.append(BookSpec(name, path, shown, config, b.get("title")))
    if not books:
        raise BookError(f"{manifest}: no [[books]]")
    return Site(str(data.get("title", "texgraph")), notice, books)


def _needs_reparse(out: Path, spec: BookSpec) -> bool:
    """The export cache dir belongs to a name; re-parse when it was filled from another book/config."""
    meta = read_meta(out)
    if meta is None:
        return False
    root = spec.path.expanduser().resolve()
    root = root.parent if root.is_file() else root
    if Path(meta.get("path", "")).resolve() != root:
        return True
    files = {f["path"] for f in meta.get("source_files", [])}
    if spec.config is not None:
        try:
            rel = str(spec.config.resolve().relative_to(root))
        except ValueError:
            rel = str(spec.config.resolve())
        return rel not in files
    return False


STATIC_META = '<meta name="texgraph-static" content="1">'


def _copy_app(dest: Path) -> None:
    if not (FRONTEND_DIST / "index.html").is_file():
        raise BookError(f"built frontend not found at {FRONTEND_DIST}: run `cd frontend && npm run build`")
    shutil.copytree(FRONTEND_DIST, dest, dirs_exist_ok=True,
                    ignore=lambda d, names: ["data"] if Path(d) == FRONTEND_DIST else [])
    # Mark the copy static: with no server behind it, the app skips its /status round trip.
    index = dest / "index.html"
    html = index.read_text(encoding="utf-8")
    if STATIC_META not in html:
        index.write_text(html.replace("</head>", f"  {STATIC_META}\n  </head>", 1), encoding="utf-8")


def _write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")


def _export_data(cache: Path, data: Path, spec: BookSpec) -> dict:
    """Copy one parsed book into data/, scrubbing machine paths. Returns its graph.json."""
    data.mkdir(parents=True, exist_ok=True)
    for f in DATA_FILES:
        if (cache / f).is_file():
            shutil.copy2(cache / f, data / f)
    for d in DATA_DIRS:
        if (cache / d).is_dir():
            shutil.copytree(cache / d, data / d, dirs_exist_ok=True)
    graph = json.loads((data / "graph.json").read_text(encoding="utf-8"))
    graph["book"]["path"] = spec.shown_path
    for f in graph["book"].get("source_files", []):   # a --config outside the book is listed absolute
        if Path(f["path"]).is_absolute():
            f["path"] = Path(f["path"]).name
    if spec.title:
        graph["book"]["title"] = spec.title
    (data / "graph.json").write_text(json.dumps(graph, ensure_ascii=False), encoding="utf-8")
    report = json.loads((data / "report.json").read_text(encoding="utf-8"))
    if (report.get("config_used") or {}).get("path"):
        report["config_used"]["path"] = Path(report["config_used"]["path"]).name
    (data / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    return graph


def _clear_out(out: Path) -> None:
    """Empty `out` if it is empty or a previous export; refuse to delete anything else."""
    if not out.exists():
        return
    if not out.is_dir():
        raise BookError(f"--out {out} exists and is not a directory")
    entries = list(out.iterdir())
    if not entries:
        return
    if not ((out / ".nojekyll").is_file() and (out / "api" / "site").is_file()):
        raise BookError(f"--out {out} is not empty and does not look like a texgraph export; "
                        "pick an empty or new directory")
    for e in entries:
        if e.is_dir() and not e.is_symlink():
            shutil.rmtree(e)
        else:
            e.unlink()


def export(site: Site, out: Path, single: bool = False, force: bool = False, output: str = "chtml") -> int:
    if single and len(site.books) != 1:
        raise BookError(f"--single needs exactly one book (the manifest has {len(site.books)})")
    _clear_out(out)
    out.mkdir(parents=True, exist_ok=True)
    (out / ".nojekyll").write_text("", encoding="utf-8")
    _copy_app(out)

    rows: list[dict] = []
    entries: list[dict] = []
    for spec in site.books:
        t0 = time.perf_counter()
        cache = cache_root() / ".export" / spec.name
        try:
            res = ensure_parsed(spec.path, force=force or _needs_reparse(cache, spec), out_dir=cache,
                                output=output, config=spec.config)
            base = out if single else out / "book" / spec.name
            if not single:
                _copy_app(base)
            graph = _export_data(res.out_dir, base / "data", spec)
        except Exception as exc:   # noqa: BLE001 -- keep going: report every book, then fail
            rows.append({"name": spec.name, "error": f"{type(exc).__name__}: {exc}"})
            continue
        info = book_info(res.out_dir, spec.name)
        report = json.loads((base / "data" / "report.json").read_text(encoding="utf-8"))
        info.update({"path": spec.shown_path, "title": graph["book"].get("title", ""), "exists": True,
                     "stale": False, "url": "./" if single else f"book/{spec.name}/"})
        entries.append(info)
        rows.append({"name": spec.name, "nodes": info["counts"]["nodes"], "edges": info["counts"]["edges"],
                     "unresolved": info["counts"]["unresolved"], "warnings": len(report.get("warnings", [])),
                     "reparsed": res.reparsed, "seconds": time.perf_counter() - t0})

    if single:   # the reader's Library link goes to <root>/library; Pages serves library.html for it
        shutil.copy2(out / "index.html", out / "library.html")
    now = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    title = site.title or (entries[0]["title"] if entries else "") or "texgraph"
    site_json = {"title": title, "notice_html": site.notice_html, "generated_at": now,
                 "generator": f"texgraph {__version__}"}
    api_dirs = [out / "api"] + ([] if single else [out / "book" / e["name"] / "api" for e in entries])
    for d in api_dirs:
        _write_json(d / "books", entries)
        _write_json(d / "site", site_json)

    print(f"{'book':28} {'nodes':>6} {'edges':>6} {'unres':>6} {'warn':>5}  status")
    for r in rows:
        if "error" in r:
            print(f"{r['name']:28} {'':>6} {'':>6} {'':>6} {'':>5}  FAILED: {r['error']}")
        else:
            how = "parsed" if r["reparsed"] else "cached"
            print(f"{r['name']:28} {r['nodes']!s:>6} {r['edges']!s:>6} {r['unresolved']!s:>6} "
                  f"{r['warnings']:>5}  {how} {r['seconds']:.1f}s")
    failed = [r for r in rows if "error" in r]
    print(f"exported {len(rows) - len(failed)}/{len(rows)} book(s) to {out}")
    return 1 if failed else 0


def book_site(book: Path, config: Path | None, notice_html: str = "", title: str | None = None) -> Site:
    """A one-book site for `texgraph export BOOK`."""
    root = book.expanduser().resolve()
    name = (root.parent if root.is_file() else root).name
    if not valid_name(name):
        name = "book"
    spec = BookSpec(name, book, _shown(root.parent if root.is_file() else root, Path.cwd()), config, title)
    return Site(title or "", notice_html, [spec])
