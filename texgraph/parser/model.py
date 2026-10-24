"""Records collected while walking the document; resolved in references.py."""
from __future__ import annotations

from dataclasses import dataclass, field

# placeholder markers inside emitted HTML / TeX, replaced after the walk
PH_OPEN, PH_CLOSE = "", ""


def ph(kind: str, idx: int) -> str:
    """kind: M = math html, R = xref html, Q = xref TeX (inside math), P = proof owner id,
    B = bibliography list, T = TikZ picture, G = PDF figure (converted to SVG)."""
    return f"{PH_OPEN}{kind}{idx}{PH_CLOSE}"


@dataclass(eq=False)
class Result:
    id: str
    type: str
    number: str
    name_tex: str
    name_html: str
    statement_tex: str
    statement_html: str
    unlabeled: bool
    file: str
    line: int
    chapter: str
    section: str
    section_title_html: str
    labels: list[str] = field(default_factory=list)
    proof_tex: list[str] = field(default_factory=list)
    proof_html: list[str] = field(default_factory=list)


@dataclass(eq=False)
class Proof:
    idx: int
    owner_hint: Result | None
    explicit_label: str | None
    file: str
    line: int
    tex: str = ""
    html: str = ""
    owner: Result | None = None
    qed_placed: bool = False


@dataclass(eq=False)
class Label:
    name: str
    kind: str          # result | equation | section | remark | other
    ref_type: str      # cleveref type: theorem env name, equation, section, chapter, item, ...
    number: str
    owner: Result | Proof | None
    anchor: str
    file: str
    line: int
    title_html: str = ""

    @property
    def node(self) -> Result | None:
        if isinstance(self.owner, Proof):
            return self.owner.owner
        return self.owner


@dataclass(eq=False)
class Ref:
    idx: int
    cmd: str
    labels: list[str]
    file: str
    line: int
    context: str       # statement | proof | proof-title | remark | <callout name> | text | heading
    owner: Result | Proof | None
    star: bool = False
    text_html: str | None = None      # \hyperref[..]{text}
    in_math: bool = False
    math_text_mode: bool = False      # ref sits inside \text{} in math
    nested_in: str | None = None      # label of the \hyperref whose text holds this ref: no link

    @property
    def node(self) -> Result | None:
        if isinstance(self.owner, Proof):
            return self.owner.owner
        return self.owner


@dataclass
class MathItem:
    tex: str
    display: bool
    raw: str           # author's source including delimiters
    file: str
    line: int
