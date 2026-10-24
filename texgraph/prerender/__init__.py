"""Locate the MathJax prerenderer: the shipped esbuild bundle, else the dev script + node_modules.

The parser's prerender driver calls `find_prerenderer()` and runs `pr.argv(node, in_json, out_json)`;
CHTML fonts are copied from `pr.fonts_dir`.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUNDLE = HERE / "prerender.bundle.mjs"          # built by `npm run build:prerender`, committed
BUNDLED_FONTS = HERE / "fonts"                   # copied by the same script
DEV_SCRIPT = HERE / "prerender.mjs"
DEV_MATHJAX = HERE.parent.parent / "frontend" / "node_modules" / "mathjax-full"
DEV_FONTS = DEV_MATHJAX / "es5" / "output" / "chtml" / "fonts" / "woff-v2"


@dataclass(frozen=True)
class Prerenderer:
    script: Path
    mathjax_dir: Path | None    # None for the bundle (MathJax inlined)
    fonts_dir: Path

    @property
    def bundled(self) -> bool:
        return self.mathjax_dir is None

    def argv(self, node: str, inp: Path, outp: Path) -> list[str]:
        if self.mathjax_dir is None:
            return [node, str(self.script), str(inp), str(outp)]
        return [node, str(self.script), str(self.mathjax_dir), str(inp), str(outp)]


def find_prerenderer() -> Prerenderer | None:
    """The bundle if present, else prerender.mjs with frontend/node_modules/mathjax-full, else None."""
    if BUNDLE.is_file():
        return Prerenderer(BUNDLE, None, BUNDLED_FONTS if BUNDLED_FONTS.is_dir() else DEV_FONTS)
    if DEV_MATHJAX.is_dir():
        return Prerenderer(DEV_SCRIPT, DEV_MATHJAX, DEV_FONTS)
    return None


def fonts_dir() -> Path | None:
    """Directory holding the MathJax CHTML .woff fonts, or None."""
    pr = find_prerenderer()
    return pr.fonts_dir if pr is not None and pr.fonts_dir.is_dir() else None
