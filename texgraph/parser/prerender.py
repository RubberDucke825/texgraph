"""Drive prerender.mjs: typeset all math in one Node run, splice the results into HTML."""
from __future__ import annotations

import json
import logging
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from ..prerender import find_prerenderer
from .model import MathItem, PH_CLOSE, PH_OPEN
from .render import attr, esc

log = logging.getLogger(__name__)


@dataclass
class Typeset:
    html: list[str]                    # per math item
    css: str
    output: str                        # svg | chtml | none
    warnings: list[dict] = field(default_factory=list)


def _fallback(items: list[MathItem]) -> list[str]:
    out = []
    for it in items:
        if it.display:
            out.append(esc(f"\\[{it.tex}\\]"))
        else:   # span.math marks math that was NOT typeset (typeset math is a bare mjx-container)
            out.append(f'<span class="math">{esc(f"\\({it.tex}\\)")}</span>')
    return out


def client_html(items: list[MathItem]) -> list[str]:
    """`--math client`: TeX in span.math with MathJax delimiters, typeset in the browser."""
    return [f'<span class="math">{esc(f"\\[{it.tex}\\]" if it.display else f"\\({it.tex}\\)")}</span>'
            for it in items]


def _client_fallback(items: list[MathItem], why: str) -> Typeset:
    return Typeset(client_html(items), "", "client",
                   [{"file": "", "line": 0, "message": f"{why}: math left for MathJax in the browser (client mode)"}])


def typeset(items: list[MathItem], macros: dict, output: str = "svg") -> Typeset:
    node = shutil.which("node")
    pr = find_prerenderer()
    if node is None or pr is None:
        return _client_fallback(items, "node not found" if node is None else "MathJax prerenderer not found")
    with tempfile.TemporaryDirectory(prefix="texgraph-") as tmp:
        inp, outp = Path(tmp) / "in.json", Path(tmp) / "out.json"
        inp.write_text(json.dumps({"items": [{"tex": it.tex, "display": it.display} for it in items],
                                   "macros": macros, "output": output, "fontURL": "/data/fonts"}))
        proc = subprocess.run(pr.argv(node, inp, outp), capture_output=True, text=True)
        if proc.returncode != 0 or not outp.exists():
            msg = (proc.stderr or proc.stdout).strip().splitlines()[-1:] or ["unknown error"]
            return _client_fallback(items, f"MathJax prerender failed ({msg[0]})")
        data = json.loads(outp.read_text())
    html_out: list[str] = []
    warnings: list[dict] = []
    for it, res in zip(items, data["results"]):
        if "html" in res:
            html_out.append(res["html"])
        else:
            warnings.append({"file": it.file, "line": it.line,
                             "message": f"math could not be typeset ({res['error']}): {it.raw[:80]}"})
            html_out.append(f'<span class="tex-unknown" title="{attr(res["error"])}">{esc(it.raw)}</span>')
    return Typeset(html_out, data["css"], data["output"], warnings)


_PH_RE = re.compile(re.escape(PH_OPEN) + r"([MRQPBTG])(\d+)" + re.escape(PH_CLOSE))


def fill(text: str, table: dict[str, dict[int, str] | list[str]]) -> str:
    """Replace placeholders; replacement text may itself contain placeholders (one more pass)."""
    def sub(m: re.Match) -> str:
        return table[m.group(1)][int(m.group(2))]
    for _ in range(3):
        if PH_OPEN not in text:
            break
        text = _PH_RE.sub(sub, text)
    return text


def copy_fonts(dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    pr = find_prerenderer()
    if pr is None:
        return
    for f in pr.fonts_dir.glob("*.woff"):
        shutil.copy2(f, dest / f.name)
