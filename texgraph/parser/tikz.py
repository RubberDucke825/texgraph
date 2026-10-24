"""Optional TikZ rendering: tikzpicture / tikzcd -> inline SVG via tectonic + dvisvgm.

Used only when both tools are on PATH and texgraph.toml does not set `[tikz] enabled = false`.
Each picture becomes a standalone document (the book's TikZ-related packages, \\usetikzlibrary /
\\tikzset lines and simple macros), compiled in a scratch directory under the texgraph cache,
never near the book. Results (and failures) are cached by a hash of that document, so re-parses
are instant. Any failure falls back to showing the source with one warning.
"""
from __future__ import annotations

import hashlib
import re
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from .config import config_home
from .preamble import Declarations

TIKZ_ENVS = ("tikzpicture", "tikzcd")
# packages a picture may need, used in the snippet when the book loads them
_PACKAGES = ["amsmath", "amssymb", "amsfonts", "mathtools", "bm", "xcolor", "stmaryrd", "mathrsfs",
             "dsfont", "bbm", "tikz", "tikz-cd", "pgfplots", "circuitikz", "tkz-euclide"]
TIMEOUT_S = 120
FAIL_MARK = "FAILED\n"


@dataclass
class TikzItem:
    source: str          # \begin{tikzpicture}..\end{tikzpicture}
    env: str
    file: str
    line: int
    fallback_html: str


def tools_available() -> bool:
    return shutil.which("tectonic") is not None and shutil.which("dvisvgm") is not None


def cache_dir() -> Path:
    return config_home() / "_tikz"


def snippet_document(item: TikzItem, decl: Declarations) -> str:
    pkgs = ["amsmath", "amssymb", "tikz"]
    if item.env == "tikzcd" or "tikz-cd" in decl.packages:
        pkgs.append("tikz-cd")
    for p in _PACKAGES:
        if p in decl.packages and p not in pkgs:
            pkgs.append(p)
    if "pgfplots" not in pkgs and "\\begin{axis}" in item.source:
        pkgs.append("pgfplots")
    lines = ["\\documentclass[border=2pt]{standalone}"]
    lines += [f"\\usepackage{{{p}}}" for p in pkgs]
    lines += decl.tikz_setup
    for name, m in decl.macros.macros.items():
        if not name.isalpha() or m.spec is not None or name.startswith("the"):
            continue
        body = "".join(t.src for t in m.body)
        args = f"[{m.nargs}]" if m.nargs else ""
        if m.default is not None:
            args += "[" + "".join(t.src for t in m.default) + "]"
        lines.append(f"\\providecommand{{\\{name}}}{args}{{{body}}}")
    lines += ["\\begin{document}", item.source, "\\end{document}", ""]
    return "\n".join(lines)


def _run_tools(doc: str, workdir: Path) -> str:
    """Compile `doc` in `workdir` and return the SVG text; raises RuntimeError on failure."""
    workdir.mkdir(parents=True, exist_ok=True)
    (workdir / "pic.tex").write_text(doc, encoding="utf-8")
    r = subprocess.run(["tectonic", "--outdir", ".", "pic.tex"], cwd=workdir, capture_output=True,
                       text=True, timeout=TIMEOUT_S)
    if r.returncode != 0 or not (workdir / "pic.pdf").is_file():
        err = next((ln for ln in (r.stderr + r.stdout).splitlines() if "error" in ln.lower()), "")
        raise RuntimeError(f"tectonic failed{': ' + err.strip() if err else ''}")
    r = subprocess.run(["dvisvgm", "--pdf", "--no-fonts", "-o", "pic.svg", "pic.pdf"], cwd=workdir,
                       capture_output=True, text=True, timeout=TIMEOUT_S)
    svg = workdir / "pic.svg"
    if r.returncode != 0 or not svg.is_file():
        raise RuntimeError("dvisvgm failed")
    return svg.read_text(encoding="utf-8")


_ID_RE = re.compile(r"""\bid=(["'])([^"']+)\1""")
_HREF_RE = re.compile(r"""\b((?:xlink:)?href)=(["'])#([^"']+)\2""")
_URL_RE = re.compile(r"url\(#([^)]+)\)")


def clean_svg(svg: str, key: str) -> str:
    """Make the SVG safe to inline: no XML prolog / comments, ids prefixed per picture."""
    svg = re.sub(r"<\?xml[^>]*\?>|<!DOCTYPE[^>]*>|<!--.*?-->", "", svg, flags=re.S).strip()
    pre = f"tz{key[:10]}-"
    svg = _ID_RE.sub(lambda m: f'id="{pre}{m.group(2)}"', svg)
    svg = _HREF_RE.sub(lambda m: f'{m.group(1)}="#{pre}{m.group(3)}"', svg)
    svg = _URL_RE.sub(lambda m: f"url(#{pre}{m.group(1)})", svg)
    return svg


def render_one(item: TikzItem, decl: Declarations) -> tuple[str | None, str]:
    """(inline SVG or None, error message)."""
    doc = snippet_document(item, decl)
    key = hashlib.sha256(doc.encode()).hexdigest()
    cdir = cache_dir()
    cached = cdir / f"{key}.svg"
    if cached.is_file():
        text = cached.read_text(encoding="utf-8")
        if text.startswith(FAIL_MARK):
            return None, text[len(FAIL_MARK):].strip() or "compile failed (cached)"
        return text, ""
    work = cdir / f"build-{key[:16]}"
    try:
        svg = clean_svg(_run_tools(doc, work), key)
        out, err = svg, ""
    except (RuntimeError, OSError, subprocess.SubprocessError) as exc:
        out, err = None, str(exc) or type(exc).__name__
    finally:
        shutil.rmtree(work, ignore_errors=True)
    cdir.mkdir(parents=True, exist_ok=True)
    cached.write_text(out if out is not None else FAIL_MARK + err, encoding="utf-8")
    return out, err


def render_all(items: list[TikzItem], decl: Declarations) -> tuple[list[str], list[dict]]:
    """HTML per item (inline SVG figure, or the source fallback) and warnings for failures."""
    if not items:
        return [], []
    with ThreadPoolExecutor(max_workers=min(4, len(items))) as pool:
        results = list(pool.map(lambda it: render_one(it, decl), items))
    html, warnings = [], []
    for it, (svg, err) in zip(items, results):
        if svg is not None:
            html.append(f'<figure class="tikz">{svg}</figure>')
        else:
            html.append(it.fallback_html)
            warnings.append({"file": it.file, "line": it.line,
                             "message": f"{it.env} could not be compiled to SVG ({err}); shown as source"})
    return html, warnings
