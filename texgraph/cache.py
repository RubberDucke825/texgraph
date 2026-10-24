"""Cache directory per book (~/.texgraph/<book>/, or $TEXGRAPH_HOME/<book>/) and staleness."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
from dataclasses import dataclass
from pathlib import Path

from .parser import Parsed, find_main, parse_book, write_outputs
from .parser import pdfsvg
from .parser.build import PARSER_VERSION

log = logging.getLogger(__name__)


def cache_root() -> Path:
    env = os.environ.get("TEXGRAPH_HOME")
    return Path(env).expanduser() if env else Path.home() / ".texgraph"


def valid_name(name: str) -> bool:
    """A cache dir name usable in URLs: no path separators, no '..', not hidden, no control chars."""
    return (bool(name) and not name.startswith(".") and ".." not in name
            and not any(c in name for c in "/\\") and all(c.isprintable() for c in name))


def read_meta(out_dir: Path) -> dict | None:
    try:
        return json.loads((out_dir / "meta.json").read_text())
    except (OSError, ValueError):
        return None


def _owner(d: Path) -> Path | None:
    meta = read_meta(d)
    return Path(meta["path"]).resolve() if meta and meta.get("path") else None


def cache_dir_for(book: Path) -> Path:
    """~/.texgraph/<basename>/, or <basename>-<hash8> when another book already owns <basename>.

    Names are stable: whichever book claimed <basename> first keeps it.
    """
    root = find_main(book)[0].resolve()
    base = cache_root() / root.name
    hashed = cache_root() / f"{root.name}-{hashlib.sha256(str(root).encode()).hexdigest()[:8]}"
    if _owner(hashed) == root:
        return hashed
    return base if _owner(base) in (None, root) else hashed


def cached_books() -> list[Path]:
    """Cache dirs holding a complete parse (meta.json present), sorted by name."""
    root = cache_root()
    if not root.is_dir():
        return []
    return sorted(d for d in root.iterdir() if d.is_dir() and valid_name(d.name) and (d / "meta.json").is_file())


def book_dir(name: str) -> Path | None:
    """The cache dir for a URL book name, or None if the name is invalid or unknown."""
    if not valid_name(name):
        return None
    d = cache_root() / name
    return d if (d / "meta.json").is_file() else None


_TITLES: dict[Path, tuple[float, str]] = {}


def _title(d: Path, meta: dict) -> str:
    if meta.get("title"):
        return meta["title"]
    g = d / "graph.json"
    try:
        mtime = g.stat().st_mtime
    except OSError:
        return ""
    hit = _TITLES.get(g)
    if hit is None or hit[0] != mtime:
        try:
            title = json.loads(g.read_text(encoding="utf-8"))["book"].get("title", "")
        except (OSError, ValueError, KeyError):
            title = ""
        hit = _TITLES[g] = (mtime, title)
    return hit[1]


def book_info(d: Path, name: str | None = None) -> dict:
    """The /api/books entry for a cache dir (CONTRACT §10)."""
    meta = read_meta(d) or {}
    name = name or d.name
    try:
        rep = json.loads((d / "report.json").read_text(encoding="utf-8"))
        counts = {"nodes": rep["counts"]["nodes"], "edges": rep["counts"]["edges"],
                  "unresolved": len(rep.get("unresolved_refs", []))}
    except (OSError, ValueError, KeyError):
        counts = {"nodes": None, "edges": None, "unresolved": None}
    path = meta.get("path", "")
    return {"name": name, "path": path, "title": _title(d, meta), "parsed_at": meta.get("parsed_at"),
            "counts": counts, "url": f"book/{name}/", "exists": bool(path) and Path(path).exists(),
            "stale": is_stale(d), "parser_version": meta.get("parser_version")}


def forget(name: str) -> Path:
    """Delete a cached book. Only removes a dir inside the cache root that holds meta.json."""
    d = book_dir(name)
    if d is None:
        raise KeyError(name)
    shutil.rmtree(d)
    return d


def is_stale(out_dir: Path) -> bool:
    meta = read_meta(out_dir)
    if meta is None or meta.get("parser_version") != PARSER_VERSION:
        return True
    root = Path(meta["path"])
    for f in meta.get("source_files", []):
        try:
            if (root / f["path"]).stat().st_mtime != f["mtime"]:
                return True
        except OSError:
            return True
    return not all((out_dir / n).exists() for n in ("graph.json", "book.html", "report.json"))


@dataclass
class EnsureResult:
    out_dir: Path
    reparsed: bool
    parsed: Parsed | None


def ensure_parsed(book: Path, force: bool = False, out_dir: Path | None = None,
                  output: str = "chtml", config: Path | None = None) -> EnsureResult:
    """Parse into the cache if stale. config=None auto-searches (book dir texgraph.toml, then
    <cache>/<book>/config.toml); an explicit config is part of source_files, so edits re-parse."""
    out = out_dir or cache_dir_for(book)
    if not force and not is_stale(out):
        return EnsureResult(out, False, None)
    parsed = parse_book(book, output=output, config=config, asset_cache=out / "assets" / pdfsvg.PREFIX)
    parsed.meta.setdefault("title", parsed.graph["book"].get("title", ""))   # for /api/books and `list`
    write_outputs(parsed, out)
    return EnsureResult(out, True, parsed)


def summary_lines(report: dict, timings: dict | None = None, limit: int = 20) -> list[str]:
    c = report["counts"]
    lines = [f"nodes {c['nodes']}  edges {c['edges']}  refs {c['refs_total']} "
             f"(to results {c['refs_to_nodes']}, {c['refs_resolved_pct']}%)  "
             f"math: {report.get('math_output', '?')}"]
    if timings:
        lines.append("time: " + ", ".join(f"{k} {v:.2f}s" for k, v in timings.items()))
    sections = [("unresolved refs", report["unresolved_refs"], lambda r: f"{r['label']} ({r['context']})"),
                ("unlabeled results", report["unlabeled_results"], lambda r: r["id"]),
                ("refs to non-results", report["non_result_refs"], lambda r: f"{r['label']} [{r['kind']}]"),
                ("self refs dropped", report["self_refs_dropped"], lambda r: f"{r['node']} -> {r['label']}"),
                ("warnings", report["warnings"], lambda r: r["message"])]
    for title, items, fmt in sections:
        lines.append(f"{title}: {len(items)}")
        for it in items[:limit]:
            lines.append(f"  {it.get('file', '')}:{it.get('line', '')}  {fmt(it)}")
        if len(items) > limit:
            lines.append(f"  ... {len(items) - limit} more (see report.json)")
    cycles = report.get("cycles", [])
    lines.append(f"cycles: {len(cycles)}")
    for cyc in cycles[:limit]:
        lines.append("  " + " -> ".join(cyc))
    return lines
