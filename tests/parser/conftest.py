from __future__ import annotations

import html
import re
from pathlib import Path

import pytest

from texgraph.parser import parse_book

PREAMBLE = r"""
\usepackage{amsmath,amsthm}
\usepackage[capitalise,noabbrev]{cleveref}
\theoremstyle{plain}
\newtheorem{theorem}{Theorem}[chapter]
\newtheorem{lemma}[theorem]{Lemma}
\newtheorem{proposition}[theorem]{Proposition}
\theoremstyle{definition}
\newtheorem{definition}[theorem]{Definition}
\theoremstyle{remark}
\newtheorem*{remark}{Remark}
"""


def make_book(tmp: Path, body: str, preamble: str = PREAMBLE, cls: str = "book",
              files: dict[str, str] | None = None) -> Path:
    tmp.mkdir(parents=True, exist_ok=True)
    (tmp / "main.tex").write_text(
        f"\\documentclass{{{cls}}}\n{preamble}\n\\begin{{document}}\n{body}\n\\end{{document}}\n")
    for name, text in (files or {}).items():
        p = tmp / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    return tmp


@pytest.fixture
def parse(tmp_path):
    counter = {"n": 0}

    def _parse(body: str, preamble: str = PREAMBLE, cls: str = "book",
               files: dict[str, str] | None = None, output: str = "none"):
        counter["n"] += 1
        book = make_book(tmp_path / f"book{counter['n']}", body, preamble, cls, files)
        return parse_book(book, output=output)
    return _parse


def nodes_by_id(parsed) -> dict:
    return {n["id"]: n for n in parsed.graph["nodes"]}


def text_of(fragment: str) -> str:
    """Visible text of an HTML fragment (math fallback keeps its TeX)."""
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", fragment))).strip()


def xrefs(fragment: str) -> list[tuple[str, str]]:
    """(data-label, text) of every xref link."""
    return [(m.group(1), text_of(m.group(2)))
            for m in re.finditer(r'<a class="xref[^"]*"[^>]*data-label="([^"]*)"[^>]*>(.*?)</a>', fragment)]
