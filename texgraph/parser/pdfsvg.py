"""PDF figures -> SVG with poppler's `pdftocairo -svg` (browsers do not render PDFs in <img>).

Each SVG is named by the PDF's content hash, `_pdfsvg/<sha256[:20]>.svg` under the book's
`assets/`, so an unchanged figure is converted once and reused by later parses. Without
`pdftocairo` (or when a conversion fails) the figure becomes `<figure class="figure-missing">`.
"""
from __future__ import annotations

import hashlib
import html
import os
import shutil
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

PREFIX = "_pdfsvg"
TIMEOUT = 60


def available() -> bool:
    return shutil.which("pdftocairo") is not None


def _missing(name: str) -> str:
    return f'<figure class="figure-missing">{html.escape(name)}</figure>'


def _convert(pdf: Path, cache: Path) -> tuple[str, bytes] | str:
    """(asset rel, svg bytes), or an error message."""
    try:
        data = pdf.read_bytes()
    except OSError as exc:
        return str(exc)
    name = f"{hashlib.sha256(data).hexdigest()[:20]}.svg"
    hit = cache / name
    if hit.is_file():
        return f"{PREFIX}/{name}", hit.read_bytes()
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "out.svg"
        try:
            proc = subprocess.run(["pdftocairo", "-svg", "-f", "1", "-l", "1", str(pdf), str(out)],
                                  capture_output=True, text=True, timeout=TIMEOUT, check=False)
        except (OSError, subprocess.TimeoutExpired) as exc:
            return f"pdftocairo failed: {exc}"
        if proc.returncode != 0 or not out.is_file():
            return f"pdftocairo failed: {(proc.stderr or '').strip()[:200] or proc.returncode}"
        svg = out.read_bytes()
    try:
        cache.mkdir(parents=True, exist_ok=True)
        tmp_hit = hit.with_suffix(f".{os.getpid()}.tmp")
        tmp_hit.write_bytes(svg)
        os.replace(tmp_hit, hit)
    except OSError:
        pass   # an unwritable cache only costs a re-conversion next time
    return f"{PREFIX}/{name}", svg


def render_all(root: Path, rels: list[str], cache: Path | None) -> tuple[list[str], dict[str, bytes], list[dict]]:
    """For each book-relative PDF: (html for the G placeholders, generated assets, warnings)."""
    if not rels:
        return [], {}, []
    if not available():
        return ([_missing(Path(r).stem) for r in rels], {},
                [{"file": "", "line": 0, "message": f"pdftocairo (poppler) not found: {len(rels)} PDF "
                  "figure(s) shown as placeholders; install poppler to render them"}])
    with tempfile.TemporaryDirectory() as tmp:
        store = cache if cache is not None else Path(tmp)
        with ThreadPoolExecutor(max_workers=min(8, os.cpu_count() or 2)) as pool:
            results = list(pool.map(lambda r: _convert(root / r, store), rels))
    html_out: list[str] = []
    generated: dict[str, bytes] = {}
    warnings: list[dict] = []
    for rel, res in zip(rels, results):
        if isinstance(res, str):
            warnings.append({"file": rel, "line": 0, "message": f"PDF figure {rel}: {res}"})
            html_out.append(_missing(Path(rel).stem))
            continue
        asset, svg = res
        generated[asset] = svg
        html_out.append(f'<img class="graphic" src="data/assets/{html.escape(asset)}" alt="">')
    return html_out, generated, warnings
