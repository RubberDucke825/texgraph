"""Theorem environments that document classes define themselves (not visible in the book source).

Best-effort tables, checked against llncs.cls (2024), acmart.dtx (v2.x) and beamerbasetheorems.sty;
the Springer svjour3/svmono tables follow the same \\spnewtheorem scheme as llncs. Anything here
can be overridden per book with `[types.<env>]` in texgraph.toml, and an environment the book
declares itself always wins. Classes without built-in theorem environments (article, book, amsart,
amsbook, elsarticle, IEEEtran, revtex4*) are not listed.
"""
from __future__ import annotations

from .preamble import Declarations, TheoremType

# (env, display, style); style "remark" makes the environment a non-node like amsthm's remark style
_SPRINGER = [
    ("theorem", "Theorem", "plain"), ("case", "Case", "remark"), ("conjecture", "Conjecture", "plain"),
    ("corollary", "Corollary", "plain"), ("definition", "Definition", "definition"),
    ("example", "Example", "definition"), ("exercise", "Exercise", "definition"),
    ("lemma", "Lemma", "plain"), ("note", "Note", "remark"), ("problem", "Problem", "definition"),
    ("property", "Property", "plain"), ("proposition", "Proposition", "plain"),
    ("question", "Question", "definition"), ("solution", "Solution", "definition"),
    ("remark", "Remark", "remark"),
]
_ACMART = [
    ("theorem", "Theorem", "plain"), ("conjecture", "Conjecture", "plain"),
    ("proposition", "Proposition", "plain"), ("lemma", "Lemma", "plain"),
    ("corollary", "Corollary", "plain"), ("example", "Example", "definition"),
    ("definition", "Definition", "definition"),
]
_BEAMER = [
    ("theorem", "Theorem", "plain"), ("corollary", "Corollary", "plain"), ("fact", "Fact", "plain"),
    ("lemma", "Lemma", "plain"), ("problem", "Problem", "plain"), ("solution", "Solution", "plain"),
    ("definition", "Definition", "definition"), ("definitions", "Definitions", "definition"),
    ("example", "Example", "definition"), ("examples", "Examples", "definition"),
]


def _springer(d: Declarations, chapter_default: bool) -> list[TheoremType]:
    """llncs / svjour3 / svmono. Default: each environment has its own counter (llncs: never reset,
    as llncs has no chapters; svmono: within chapter). `envcountsame`: all share the theorem
    counter. `envcountsect`: numbered within section. `envcountchap` (svmono): within chapter."""
    opts = set(d.class_options)
    same = "envcountsame" in opts
    if "envcountsect" in opts:
        parent = "section"
    elif chapter_default or "envcountchap" in opts:
        parent = "chapter"
    else:
        parent = None
    out = []
    for env, display, style in _SPRINGER:
        counter = "theorem" if same else env
        out.append(TheoremType(env, display, counter, style, parent if counter == env else None))
    out.append(TheoremType("claim", "Claim", None, "plain"))
    return out


def _acmart(d: Declarations) -> list[TheoremType]:
    if any(o.replace(" ", "") == "acmthm=false" for o in d.class_options):
        return []
    return [TheoremType(env, display, "theorem", style, "section" if env == "theorem" else None)
            for env, display, style in _ACMART]


def _beamer(d: Declarations) -> list[TheoremType]:
    """beamer declares numbered environments but its default theorem template hides the number;
    they become nodes only with \\setbeamertemplate{theorems}[numbered] (or [ams style])."""
    if "notheorems" in d.class_options:
        return []
    numbered = d.beamer_numbered
    parent = "section" if "envcountsect" in d.class_options else None
    return [TheoremType(env, display, "theorem" if numbered else None, style,
                        parent if env == "theorem" else None)
            for env, display, style in _BEAMER]


CLASSES = {
    "llncs": lambda d: _springer(d, False),
    "svjour3": lambda d: _springer(d, False),
    "svjour": lambda d: _springer(d, False),
    "svmono": lambda d: _springer(d, True),
    "svmult": lambda d: _springer(d, True),
    "acmart": _acmart,
    "beamer": _beamer,
}


def apply_class_theorems(d: Declarations) -> list[str]:
    """Add the document class's built-in theorem environments that the book does not declare.
    Returns the names added."""
    make = CLASSES.get(d.doc_class)
    if make is None:
        return []
    added = []
    for tt in make(d):
        if tt.env in d.theorems:
            continue
        d.theorems[tt.env] = tt
        if tt.counter == tt.env:
            d.own_counters.setdefault(tt.env, tt.parent)
        added.append(tt.env)
    return added
