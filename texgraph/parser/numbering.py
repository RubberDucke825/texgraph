"""LaTeX counters: step, reset-within, and \\the<counter> formatting."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

_FMT_CMD = re.compile(r"\\(arabic|roman|Roman|alph|Alph)\s*\{([^{}]*)\}")
_THE_CMD = re.compile(r"\\the([A-Za-z]+)")


def _roman(n: int) -> str:
    vals = [(1000, "m"), (900, "cm"), (500, "d"), (400, "cd"), (100, "c"), (90, "xc"),
            (50, "l"), (40, "xl"), (10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i")]
    out = []
    for v, s in vals:
        while n >= v:
            out.append(s)
            n -= v
    return "".join(out)


def _alph(n: int) -> str:
    return chr(ord("a") + n - 1) if 1 <= n <= 26 else str(n)


FORMATS = {
    "arabic": str,
    "roman": _roman,
    "Roman": lambda n: _roman(n).upper(),
    "alph": _alph,
    "Alph": lambda n: _alph(n).upper(),
}


@dataclass
class Counter:
    value: int = 0
    parent: str | None = None
    fmt: str = "arabic"
    prefix: bool = True      # \the<counter> shows the parent's number (False after \counterwithin*)


@dataclass
class Counters:
    c: dict[str, Counter] = field(default_factory=dict)
    # \renewcommand{\the<counter>}{...} templates, e.g. {"assumption": r"A\arabic{assumption}"}
    templates: dict[str, str] = field(default_factory=dict)

    @classmethod
    def for_class(cls, doc_class: str) -> "Counters":
        self = cls()
        has_chapter = doc_class in ("book", "report", "memoir", "scrbook", "scrreprt")
        self.new("part", fmt="Roman")
        if has_chapter:
            self.new("chapter")
        top = "chapter" if has_chapter else None
        self.new("section", top)
        self.new("subsection", "section")
        self.new("subsubsection", "subsection")
        self.new("paragraph", "subsubsection")
        self.new("subparagraph", "paragraph")
        for name in ("equation", "figure", "table", "footnote"):
            self.new(name, top)
        self.new("secnumdepth")
        self.c["secnumdepth"].value = 2 if has_chapter else 3
        return self

    def new(self, name: str, parent: str | None = None, fmt: str = "arabic") -> None:
        if name not in self.c:
            self.c[name] = Counter(0, parent, fmt)
        elif parent is not None:
            self.c[name].parent = parent

    def within(self, name: str, parent: str | None) -> None:
        self.new(name)
        self.c[name].parent = parent

    def step(self, name: str) -> None:
        self.new(name)
        self.c[name].value += 1
        self._reset_children(name)

    def set(self, name: str, value: int) -> None:
        self.new(name)
        self.c[name].value = value

    def _reset_children(self, name: str) -> None:
        for child, ctr in self.c.items():
            if ctr.parent == name and child != name:
                ctr.value = 0
                self._reset_children(child)

    def value(self, name: str) -> int:
        return self.c[name].value if name in self.c else 0

    def the(self, name: str, _depth: int = 0) -> str:
        ctr = self.c.get(name)
        if ctr is None:
            return ""
        if name in self.templates and _depth < 10:
            return self._expand_template(self.templates[name], _depth + 1)
        s = FORMATS.get(ctr.fmt, str)(ctr.value)
        if ctr.parent and ctr.prefix and ctr.parent in self.c:
            return f"{self.the(ctr.parent)}.{s}"
        return s

    def _expand_template(self, tpl: str, depth: int) -> str:
        """Evaluate a \\the<counter> redefinition: \\arabic{c} & co., \\the<c>, literal text."""
        s = _FMT_CMD.sub(lambda m: FORMATS[m.group(1)](self.value(m.group(2).strip())), tpl)
        s = _THE_CMD.sub(lambda m: self.the(m.group(1), depth) if m.group(1) in self.c else m.group(0), s)
        return re.sub(r"[{}]|\\(?:relax|protect)\b\s*", "", s).strip()
