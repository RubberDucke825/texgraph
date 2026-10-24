"""Document walker: tree -> HTML (with placeholders) + results, labels, refs, proofs, math.

Numbers, labels and refs are collected in document order; anything that needs the whole
document (ref text, proof owners given by "Proof of \\cref{..}", math typesetting) is left as a
placeholder (model.ph) and filled in by references.finalize / the prerender step.
"""
from __future__ import annotations

import html
import logging
import os
import re
import unicodedata
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path

from . import tree as T
from .bib import Bibliography
from .tikz import TIKZ_ENVS, TikzItem
from .macros import instantiate, read_argument, read_macro_args, read_optional, substitute
from .model import PH_OPEN, Label, MathItem, Proof, Ref, Result, ph
from .numbering import Counters, _roman
from .preamble import Callout, Declarations, TheoremType, _keyvals
from .tokenizer import CMD, PAR, PARAM, SPECIAL, TEXT, VERB, WS, Token, join, tokenize

log = logging.getLogger(__name__)

MULTI_REF = {"cref", "Cref", "labelcref", "cpageref", "Cpageref", "vref", "Vref"}
MATH_TEXT_CMDS = {"tag", "text", "textrm", "textup", "textnormal", "mbox", "textbf", "textit", "textsf",
                  "texttt", "textmd", "textsl", "emph", "intertext", "shortintertext", "hbox"}
LEVELS = {"part": (-1, "h1"), "chapter": (0, "h1"), "section": (1, "h2"), "subsection": (2, "h3"),
          "subsubsection": (3, "h4"), "paragraph": (4, "h5"), "subparagraph": (5, "h6")}
MULTILINE_MATH = {"align", "gather", "flalign", "alignat", "eqnarray"}
# environments _env renders itself (anything else not declared by the book is "unknown")
KNOWN_ENVS = {"document", "proof", "enumerate", "itemize", "description", "compactenum",
              "compactitem", "center", "flushleft", "flushright", "quote", "quotation", "verse",
              "abstract", "minipage", "small", "footnotesize", "figure", "figure*", "table",
              "table*", "wrapfigure", "tabular", "tabular*", "tabularx", "array", "verbatim",
              "verbatim*", "Verbatim", "lstlisting", "minted", "comment", "thebibliography",
              "frame", "list", "frontmatter", "keyword", "keywords", "sloppypar", "spacing", "singlespace",
              "onehalfspace", "doublespace", "adjustwidth", "landscape", "samepage", "multicols",
              "multicols*", "otherlanguage", "otherlanguage*", "linenumbers", "refsection", "titlepage",
              "acknowledgments", "acknowledgements", "acks", "longtable", "bibchapter", "biblist"}
# drawing / code environments we cannot render: shown as source, one warning per environment
OPAQUE_ENVS = {"tikzpicture", "pgfpicture", "tikzcd", "forest", "circuitikz", "axis",
               "algorithmic", "algorithmic*", "pspicture", "picture"}

ACCENTS = {"'": "\u0301", "`": "\u0300", "^": "\u0302", '"': "\u0308", "~": "\u0303",
           "=": "\u0304", ".": "\u0307", "u": "\u0306", "v": "\u030c", "H": "\u030b",
           "c": "\u0327", "k": "\u0328", "r": "\u030a", "d": "\u0323", "b": "\u0331", "t": "\u0361"}
SYMBOLS = {
    "o": "ø", "O": "Ø", "ae": "æ", "AE": "Æ", "oe": "œ", "OE": "Œ", "aa": "å", "AA": "Å",
    "ss": "ß", "l": "ł", "L": "Ł", "i": "ı", "j": "ȷ",
    "ldots": "…", "dots": "…", "textellipsis": "…", "S": "§", "P": "¶", "copyright": "©",
    "textregistered": "®", "texttrademark": "™", "pounds": "£", "textdollar": "$", "dag": "†",
    "ddag": "‡", "textbullet": "•", "textperiodcentered": "·", "textendash": "–",
    "textemdash": "—", "textquoteleft": "‘", "textquoteright": "’", "textquotedblleft": "“",
    "textquotedblright": "”", "textless": "&lt;", "textgreater": "&gt;", "textbar": "|",
    "textasciitilde": "~", "textquotesingle": "'", "textasciigrave": "`", "tab": " ", "textasciicircum": "^", "textunderscore": "_", "textbackslash": "\\",
    "slash": "/", "LaTeX": "LaTeX", "TeX": "TeX", "LaTeXe": "LaTeX2ε", "textdegree": "°",
    "quad": "\u2003", "qquad": "\u2003\u2003", "enspace": "\u2002", "thinspace": "\u202f",
    "nobreakspace": "&nbsp;", "textvisiblespace": "␣", "checkmark": "✓",
    ",": "\u202f", ";": "\u2005", ":": "\u2005", ">": "\u2005", " ": " ", "\n": " ", "\t": " ",
    "!": "", "/": "", "@": "", "-": "", "&": "&amp;", "%": "%", "$": "$", "#": "#",
    "_": "_", "{": "{", "}": "}",
}
FONT_CMDS = {"emph": "em", "textit": "em", "textsl": "em", "textbf": "strong", "texttt": "code",
             "textsc": 'span class="smallcaps"', "textrm": "span", "textup": "span",
             "textnormal": "span", "textmd": "span", "textsf": 'span class="sans"',
             "underline": "u", "uline": "u", "sout": "s", "textsuperscript": "sup",
             "textsubscript": "sub", "mbox": "span", "hbox": "span", "fbox": 'span class="fbox"',
             "framebox": 'span class="fbox"', "makebox": "span", "text": "span"}
FONT_SWITCHES = {"bfseries": "strong", "bf": "strong", "itshape": "em", "it": "em", "em": "em",
                 "slshape": "em", "sl": "em", "ttfamily": "code", "tt": "code",
                 "scshape": 'span class="smallcaps"', "sc": 'span class="smallcaps"'}
IGNORE = {
    "noindent", "indent", "medskip", "smallskip", "bigskip", "newpage", "clearpage",
    "cleardoublepage", "pagebreak", "nopagebreak", "hfill", "vfill", "centering", "raggedright",
    "raggedleft", "protect", "relax", "leavevmode", "tableofcontents", "listoffigures",
    "listoftables", "makeatletter", "makeatother", "sloppy", "fussy", "null", "normalsize",
    "small", "footnotesize", "scriptsize", "tiny", "large", "Large", "LARGE", "huge", "Huge",
    "selectfont", "onecolumn", "twocolumn", "printbibliography", "nobreak", "allowbreak",
    "ignorespaces", "unskip", "strut", "hline", "toprule", "midrule", "bottomrule", "upshape",
    "mdseries", "rmfamily", "sffamily", "normalfont", "rm", "sf", "displaystyle", "textstyle",
    "frenchspacing", "nonfrenchspacing", "flushbottom", "raggedbottom", "noalign", "par",
    "maketitle", "appendix", "phantomsection", "frontmatter", "mainmatter", "backmatter", "begingroup", "endgroup",
    "xspace", "swapnumbers", "pause", "allowdisplaybreaks", "maketitle", "makeatletter", "onehalfspacing",
    "doublespacing", "singlespacing", "noqed", "printindex", "printglossary", "printnomenclature",
    "newpage", "ignorespacesafterend", "hrule", "hrulefill", "dotfill", "break", "goodbreak",
    "titlepage", "theendnotes", "listofalgorithms", "FloatBarrier", "newblock", "medbreak", "smallbreak",
    "bigbreak", "centerline", "nolinebreak", "flushright", "flushleft", "makeglossaries", "makeindex",
    "endhead", "endfirsthead", "endfoot", "endlastfoot", "printglossaries",
}
# commands whose arguments are swallowed silently: spec chars  * = optional star,
# [ = optional arg, { = mandatory arg
SKIP_ARGS = {
    "vspace": "*{", "addvspace": "{", "addcontentsline": "{{{", "addtocontents": "{{",
    "setlength": "{{", "addtolength": "{{", "usepackage": "[{", "RequirePackage": "[{",
    "documentclass": "[{", "newtheorem": "*{[{[", "newmdtheoremenv": "[{[{[", "theoremstyle": "{", "declaretheorem": "[{",
    "declaretheoremstyle": "[{", "newcommand": "*{[[{", "renewcommand": "*{[[{",
    "providecommand": "*{[[{", "DeclareRobustCommand": "*{[[{", "DeclareMathOperator": "*{{",
    "newtcolorbox": "[{[[{", "renewtcolorbox": "[{[[{", "DeclareTColorBox": "{{{",
    "newenvironment": "*{[[{{", "renewenvironment": "*{[[{{", "crefname": "{{{",
    "Crefname": "{{{", "crefformat": "{{", "Crefformat": "{{", "creflabelformat": "{{",
    "title": "[{", "author": "{", "date": "{", "graphicspath": "{", "numberwithin": "*{{",
    "counterwithin": "*{{", "counterwithout": "*{{", "hypersetup": "{", "newcounter": "{[",
    "pagestyle": "{", "thispagestyle": "{", "pagenumbering": "{", "bibliographystyle": "{",
    "bibliography": "{", "addbibresource": "[{", "nocite": "{", "color": "[{",
    "definecolor": "{{{", "colorlet": "{{", "tcbset": "{", "setlist": "[{", "geometry": "{",
    "enlargethispage": "*{", "phantom": "{", "hphantom": "{", "vphantom": "{", "index": "{",
    "glossary": "{", "markboth": "{{", "markright": "{", "input": "{", "include": "{",
    "includeonly": "{", "linespread": "{", "setcounter": "{{", "addtocounter": "{{",
    "stepcounter": "{", "refstepcounter": "{", "tcbuselibrary": "{", "usetikzlibrary": "{",
    "crefalias": "{{", "label": "{", "theorembodyfont": "{", "theoremheaderfont": "{",
    "vskip": "", "hskip": "", "kern": "", "linebreak": "[", "newline": "",
    # ntheorem / amsthm / thmtools / tcolorbox / xparse / mathtools declarations (scanned in preamble.py)
    "theoremseparator": "{", "theoremsymbol": "{", "theoremprework": "{", "theorempostwork": "{",
    "theoremindent": "{", "theoremnumbering": "{", "theoremclass": "{", "theorempreskip": "{",
    "theorempostskip": "{", "theoreminframepreskip": "{", "theoreminframepostskip": "{",
    "newtheoremstyle": "{{{{{{{{{", "spnewtheorem": "*{[{[{{", "newtcbtheorem": "[{{{{",
    "renewtcbtheorem": "[{{{{", "NewDocumentCommand": "{{{", "RenewDocumentCommand": "{{{",
    "ProvideDocumentCommand": "{{{", "DeclareDocumentCommand": "{{{", "NewExpandableDocumentCommand": "{{{",
    "NewDocumentEnvironment": "{{{{", "RenewDocumentEnvironment": "{{{{", "DeclareDocumentEnvironment": "{{{{",
    "DeclarePairedDelimiter": "{{{", "DeclarePairedDelimiterX": "{[{{{", "AtBeginDocument": "{",
    "AtEndDocument": "{", "AtEndPreamble": "{", "excludecomment": "{", "includecomment": "{",
    "newlength": "{", "captionsetup": "[{", "lstset": "{", "setminted": "[{", "tikzset": "{",
    "pgfplotsset": "{", "usepgfplotslibrary": "{", "newif": "{", "newtoggle": "{", "toggletrue": "{",
    "togglefalse": "{", "NewTColorBox": "{{{", "DeclareTColorBox": "{{{", "tcbuselibrary": "{",
    # title-page metadata (rendered by \maketitle from preamble.py's scan)
    "address": "[{", "curraddr": "[{", "email": "[{", "urladdr": "[{", "dedicatory": "{",
    "keywords": "{", "subjclass": "[{", "affil": "[{", "affiliation": "{", "institute": "{",
    "titlerunning": "{", "authorrunning": "{", "subtitle": "{", "ccsdesc": "[{", "setcopyright": "{",
    "acmConference": "[{{{", "acmYear": "{", "acmDOI": "{", "acmISBN": "{", "orcid": "{",
    "corref": "{", "cortext": "[{", "fntext": "[{", "ead": "[{", "journal": "{", "runningtitle": "{",
    "runningauthor": "{", "shorttitle": "{", "shortauthors": "{",
    # beamer
    "usetheme": "[{", "usecolortheme": "[{", "usefonttheme": "[{", "useinnertheme": "[{",
    "useoutertheme": "[{", "setbeamertemplate": "{[[", "setbeamercolor": "*{{", "setbeamerfont": "*{{",
    "setbeamersize": "{", "AtBeginSection": "[{", "AtBeginSubsection": "[{", "logo": "{",
    "titlegraphic": "{", "framesubtitle": "{", "tnotetext": "[{", "hyphenation": "{",
    "TabPositions": "{", "NumTabs": "{",
    # glossaries / microtype / hyperref bookmarks / rules: no visible output in the reader
    "glsadd": "[{", "glsaddall": "[", "setglossarystyle": "{", "loadglsentries": "[{",
    "newglossaryentry": "{{", "microtypesetup": "{", "pdfbookmark": "[{{", "rule": "[{{",
    "externaldocument": "[{",
}
_INCLUDES = {"input", "include", "import", "subimport"}
# page-breaking commands inside math that MathJax does not know: dropped (with their [n] / =<number>)
_MATH_NOOPS = {"allowbreak", "displaybreak", "postdisplaypenalty", "predisplaypenalty", "penalty",
               "nobreak", "pagebreak", "nopagebreak"}


def _strip_math_noops(toks: list[Token]) -> list[Token]:
    out: list[Token] = []
    i = 0
    while i < len(toks):
        t = toks[i]
        if not (t.kind == CMD and t.value in _MATH_NOOPS):
            out.append(t)
            i += 1
            continue
        i += 1
        if i < len(toks) and toks[i].is_char("["):              # \displaybreak[3]
            k = next((k for k in range(i, min(i + 6, len(toks))) if toks[k].is_char("]")), None)
            i = k + 1 if k is not None else i
        elif t.value.endswith("penalty"):                       # \postdisplaypenalty=100
            while i < len(toks) and toks[i].kind == WS:
                i += 1
            if i < len(toks) and toks[i].kind == TEXT:
                m = re.match(r"\s*=?\s*-?\d+", toks[i].value)
                if m:
                    rest = toks[i].value[m.end():]
                    if rest:
                        toks = toks[:i] + [Token(TEXT, rest, rest, toks[i].file, toks[i].line)] + toks[i + 1:]
                    else:
                        i += 1
    return out


CITE_CMDS = {"cite", "citep", "citet", "parencite", "textcite", "autocite", "Cite", "Citep", "Citet",
             "Parencite", "Textcite", "Autocite", "footcite", "smartcite", "Smartcite", "supercite",
             "citealp", "citealt", "Citealp", "Citealt", "citeauthor", "Citeauthor", "citeyear",
             "citeyearpar", "citenum", "cites", "parencites"}
TEXTUAL_CITES = {"citet", "Citet", "textcite", "Textcite"}
OVERLAY_CMDS = {"only", "uncover", "visible", "invisible", "onslide", "alert", "structure"}


@dataclass(frozen=True)
class Ctx:
    where: str = "text"                   # report context of refs, see model.Ref
    owner: Result | Proof | None = None    # edges go to this result / proof
    label_owner: Result | Proof | None = None
    proof: Proof | None = None
    enum_depth: int = 0
    float_kind: str | None = None
    expanded: bool = False                 # nodes come from a macro expansion already
    in_hyperref: str | None = None         # label of the enclosing \hyperref[..]{text}


@dataclass
class Target:
    """What a \\label refers to (LaTeX's \\@currentlabel)."""
    kind: str
    ref_type: str
    number: str
    title_html: str = ""


class Out:
    """Collects inline HTML into paragraphs (block mode) or a flat string (inline mode)."""

    def __init__(self, block: bool):
        self.block = block
        self.parts: list[str] = []
        self.para: list[str] = []

    def text(self, s: str) -> None:
        (self.para if self.block else self.parts).append(s)

    def blk(self, s: str) -> None:
        if self.block:
            self.flush()
        self.parts.append(s)

    def par(self) -> None:
        if self.block:
            self.flush()
        else:
            self.parts.append(" ")

    def flush(self) -> None:
        content = "".join(self.para).strip()
        self.para = []
        if content:
            self.parts.append(f"<p>{content}</p>")

    def html(self) -> str:
        if self.block:
            self.flush()
        return "".join(self.parts)


def esc(s: str) -> str:
    return html.escape(s, quote=False)


def attr(s: str) -> str:
    return html.escape(s, quote=True)


_LIG = [("---", "—"), ("--", "–"), ("``", "“"), ("''", "”"), ("`", "‘"), ("'", "’")]


def text_html(s: str) -> str:
    s = esc(s)
    for a, b in _LIG:
        if a in s:
            s = s.replace(a, b)
    return s


def flatten(nodes: list) -> list[Token]:
    out: list[Token] = []
    for nd in nodes:
        out.extend(T.node_tokens(nd))
    return out


def src(nodes: list | None) -> str:
    return join(flatten(nodes or [])).strip()


def _col_count(spec: str) -> int:
    """Number of columns in a tabular preamble (l c r p{..} m{..} b{..} X S, *{n}{..})."""
    def strip_groups(x: str) -> str:
        out, depth = [], 0
        for ch in x:
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
            elif depth == 0:
                out.append(ch)
        return "".join(out)
    spec = re.sub(r"\\[A-Za-z]+", "", spec)
    spec = re.sub(r"\[[^\]]*\]", "", spec)          # S[table-format=..], column options
    total = 0
    while True:
        m = re.search(r"\*\{(\d+)\}\{", spec)
        if not m:
            break
        depth, k = 1, m.end()
        while k < len(spec) and depth:
            depth += {"{": 1, "}": -1}.get(spec[k], 0)
            k += 1
        total += int(m.group(1)) * _col_count(spec[m.end():k - 1])
        spec = spec[:m.start()] + spec[k:]
    spec = re.sub(r"[@!<>]\{", "{", spec)
    return total + sum(1 for ch in strip_groups(spec) if ch in "lcrpmbXSLCRJYZ")


def css_name(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]", "-", name.replace("*", "-star"))


class Walker:
    def __init__(self, decl: Declarations, root: Path | None = None):
        self.decl = decl
        self.root = root
        self.macros = decl.macros
        self.counters = Counters.for_class(decl.doc_class)
        for name, parent in decl.own_counters.items():
            self.counters.within(name, parent)
        for tt in decl.theorems.values():
            if tt.counter:
                self.counters.new(tt.counter)
        for name, parent in decl.numberwithin:
            self.counters.within(name, parent)
        for name in decl.counter_nostar:
            self.counters.c[name].prefix = False
        for op, name, val in decl.counter_ops:
            self.counters.set(name, val if op == "set" else self.counters.value(name) + val)
        self.ref_cmds = decl.ref_cmds
        self.multi_ref = MULTI_REF | decl.config_ref_cmds
        for mname, m in decl.macros.macros.items():   # \renewcommand{\the<counter>}
            if mname.startswith("the") and m.nargs == 0 and mname[3:] in self.counters.c:
                self.counters.templates[mname[3:]] = join(m.body)
        self.has_chapter = "chapter" in self.counters.c
        self.results: list[Result] = []
        self.labels: dict[str, Label] = {}
        self.label_order: list[str] = []
        self.refs: list[Ref] = []
        self.proofs: list[Proof] = []
        self.math: list[MathItem] = []
        self._math_index: dict[tuple[str, bool], int] = {}
        self.warnings: list[dict] = []
        self.images: list[str] = []
        self.pdf_figures: list[str] = []      # PDF images (book-relative), converted to SVG by build
        self._pdf_index: dict[str, int] = {}
        self._pdft_depth = 0
        self.extra_files: list[str] = []      # files read at render time (staleness)
        self.emitted_ids: set[str] = set()
        self.target = Target("other", "page", "")
        self.mainmatter = True
        self.in_appendix = False
        self.auto_id = 0
        self.cur_chapter = ""
        self.cur_section = ("", "")
        self.last_result: Result | None = None
        self.bib = Bibliography()
        self.bib_placed = False
        self.tikz_enabled = False          # set by build when tectonic + dvisvgm are available
        self.tikz_items: list[TikzItem] = []

    # ------------------------------------------------------------------ entry points
    def render_document(self, nodes: list) -> str:
        doc = next((nd for nd in nodes if isinstance(nd, T.Env) and nd.name == "document"), None)
        body = doc.children if doc is not None else nodes
        return '<article class="book">\n' + self.block(body, Ctx()) + "\n</article>\n"

    def block(self, nodes: list, ctx: Ctx) -> str:
        out = Out(True)
        self._render(nodes, ctx, out)
        return out.html()

    def inline(self, nodes: list | None, ctx: Ctx) -> str:
        out = Out(False)
        self._render(nodes or [], ctx, out)
        return "".join(out.parts).strip()

    def warn(self, file: str, line: int, message: str) -> None:
        self.warnings.append({"file": file, "line": line, "message": message})

    # ------------------------------------------------------------------ argument helpers
    @staticmethod
    def _skip(nodes: list, j: int, par: bool = False) -> int:
        while j < len(nodes) and isinstance(nodes[j], Token) and (
                nodes[j].kind == WS or (par and nodes[j].kind == PAR)):
            j += 1
        return j

    def _arg(self, nodes: list, j: int) -> tuple[list | None, int]:
        j = self._skip(nodes, j)
        if j >= len(nodes):
            return None, j
        nd = nodes[j]
        if isinstance(nd, T.Group):
            return nd.children, j + 1
        if isinstance(nd, Token):
            if nd.kind == PAR:
                return None, j
            if nd.kind == TEXT and len(nd.value) > 1:
                head = Token(TEXT, nd.value[0], nd.value[0], nd.file, nd.line)
                nodes[j] = Token(TEXT, nd.value[1:], nd.value[1:], nd.file, nd.line)
                return [head], j
        return [nd], j + 1

    def _opt(self, nodes: list, j: int) -> tuple[list | None, int]:
        k = self._skip(nodes, j)
        if k >= len(nodes) or not (isinstance(nodes[k], Token) and nodes[k].is_char("[")):
            return None, j
        depth = 0
        for m in range(k, len(nodes)):
            nd = nodes[m]
            if isinstance(nd, Token) and nd.is_char("["):
                depth += 1
            elif isinstance(nd, Token) and nd.is_char("]"):
                depth -= 1
                if depth == 0:
                    return nodes[k + 1:m], m + 1
        return None, j

    def _star(self, nodes: list, j: int) -> tuple[bool, int]:
        if j < len(nodes) and isinstance(nodes[j], Token) and nodes[j].kind == TEXT \
                and nodes[j].value.startswith("*"):
            t = nodes[j]
            if len(t.value) == 1:
                return True, j + 1
            nodes[j] = Token(TEXT, t.value[1:], t.value[1:], t.file, t.line)
            return True, j
        return False, j

    def _skip_spec(self, nodes: list, j: int, spec: str) -> int:
        for c in spec:
            if c == "*":
                _, j = self._star(nodes, j)
            elif c == "[":
                _, j = self._opt(nodes, j)
            else:
                _, j = self._arg(nodes, j)
        return j

    # ------------------------------------------------------------------ main dispatch
    def _render(self, nodes: list, ctx: Ctx, out: Out) -> None:
        nodes = list(nodes)
        i = 0
        while i < len(nodes):
            nd = nodes[i]
            try:
                if isinstance(nd, Token):
                    if nd.kind == CMD:
                        i = self._command(nodes, i, ctx, out)
                        continue
                    self._token(nd, out)
                elif isinstance(nd, T.Group):
                    saved = self.target
                    self._render(nd.children, ctx, out)
                    self.target = saved
                elif isinstance(nd, T.Env):
                    saved = self.target
                    self._env(nd, ctx, out)
                    self.target = saved
                elif isinstance(nd, T.Math):
                    self._math(nd, ctx, out)
            except Exception as exc:  # one malformed construct must not kill the document
                file, line = T.node_line(nd)
                log.debug("render failure", exc_info=True)
                self.warn(file, line, f"could not render ({type(exc).__name__}: {exc}); shown as source")
                out.blk(f'<pre class="tex-unknown">{esc(src([nd]))}</pre>')
            i += 1

    def _token(self, t: Token, out: Out) -> None:
        k = t.kind
        if k == TEXT:
            out.text(text_html(t.value))
        elif k == WS:
            out.text(" ")
        elif k == PAR:
            out.par()
        elif k == SPECIAL:
            out.text({"~": "&nbsp;", "&": " ", "{": "", "}": ""}.get(t.value, esc(t.value)))
        elif k == PARAM:
            out.text(esc(t.src))
        elif k == VERB:
            out.text(f"<code>{esc(t.value)}</code>")

    # ------------------------------------------------------------------ commands
    def _command(self, nodes: list, i: int, ctx: Ctx, out: Out) -> int:
        t: Token = nodes[i]
        name = t.value
        j = i + 1

        if name in self.decl.config_ref_cmds:
            return self._ref(nodes, i, ctx, out)
        if name in self.macros and not ctx.expanded:
            return self._expand_text_macro(nodes, i, ctx, out)

        if name in self.ref_cmds:
            return self._ref(nodes, i, ctx, out)
        if name == "label":
            arg, j = self._arg(nodes, j)
            self._label(src(arg), ctx, out, t)
            return j
        if name in LEVELS:
            return self._heading(nodes, i, ctx, out)
        if name in FONT_CMDS:
            arg, j = self._arg(nodes, j) if name not in ("makebox", "framebox") else \
                self._arg(nodes, self._skip_spec(nodes, j, "[["))
            tag = FONT_CMDS[name]
            out.text(f"<{tag}>{self.inline(arg, ctx)}</{tag.split()[0]}>")
            return j
        if name in FONT_SWITCHES:
            rest = nodes[j:]
            tag = FONT_SWITCHES[name]
            if out.block and any(isinstance(r, (T.Env, T.Math)) and getattr(r, "display", True)
                                 or (isinstance(r, Token) and r.kind == PAR) for r in rest):
                return j   # switch spanning blocks: ignore the style rather than mis-nest tags
            out.text(f"<{tag}>{self.inline(rest, ctx)}</{tag.split()[0]}>")
            return len(nodes)
        if name in ACCENTS and (len(name) == 1 or self._arg_follows(nodes, j)):
            arg, j = self._arg(nodes, j)
            base = src(arg)
            base = {"\\i": "i", "\\j": "j"}.get(base, base) or " "
            out.text(esc(unicodedata.normalize("NFC", base[0] + ACCENTS[name] + base[1:])))
            return j
        if name in SYMBOLS:
            out.text(SYMBOLS[name])
            return j
        if name == "\\":
            _, j = self._star(nodes, j)
            _, j = self._opt(nodes, j)
            out.text("<br>")
            return j
        if name in ("newline", "linebreak"):
            _, j = self._opt(nodes, j)
            out.text("<br>")
            return j
        if name == "today":
            out.text(date.today().strftime("%B %-d, %Y"))
            return j
        if name in ("hspace", "hskip"):
            j = self._skip_spec(nodes, j, "*{")
            out.text(" ")
            return j
        if name == "par":
            out.par()
            return j
        if name == "item":
            self.warn(t.file, t.line, "\\item outside a list")
            _, j = self._opt(nodes, j)
            return j
        if name in ("qedhere", "qed"):
            if name == "qed" or ctx.proof is not None:
                out.text('<span class="qed">□</span>')
                if ctx.proof is not None:
                    ctx.proof.qed_placed = True
            return j
        if name in ("frontmatter", "backmatter"):
            self.mainmatter = False
            return j
        if name == "mainmatter":
            self.mainmatter = True
            return j
        if name == "appendix":
            top = "chapter" if self.has_chapter else "section"
            self.counters.set(top, 0)
            self.counters.c[top].fmt = "Alph"
            self.in_appendix = True
            return j
        if name in ("setcounter", "addtocounter"):
            a, j = self._arg(nodes, j)
            b, j = self._arg(nodes, j)
            try:
                v = int(src(b))
                cname = src(a)
                self.counters.set(cname, v if name == "setcounter" else self.counters.value(cname) + v)
            except ValueError:
                pass
            return j
        if name in ("stepcounter", "refstepcounter"):
            a, j = self._arg(nodes, j)
            self.counters.step(src(a))
            return j
        if name == "maketitle":
            out.blk(self._maketitle(ctx))
            return j
        if name in ("and", "AND"):
            out.text(", ")
            return j
        if name == "thanks":
            arg, j = self._arg(nodes, j)
            out.text(f'<span class="footnote">{self.inline(arg, ctx)}</span>')
            return j
        if name in ("bibliography", "printbibliography"):
            j = self._skip_spec(nodes, j, "{" if name == "bibliography" else "[")
            if not self.bib_placed:
                self.bib_placed = True
                out.blk(ph("B", 0))
            return j
        if name == "nocite":
            arg, j = self._arg(nodes, j)
            for k in src(arg).split(","):
                if k.strip():
                    self.bib.cite(k.strip())
            return j
        if name == "frametitle":
            _, j = self._opt(nodes, j)
            arg, j = self._arg(nodes, j)
            out.blk(f'<h4 class="frametitle">{self.inline(arg, ctx)}</h4>')
            return j
        if name in OVERLAY_CMDS:
            j = self._skip_overlay(nodes, j)
            arg, j = self._arg(nodes, j)
            out.text(self.inline(arg, ctx))
            return j
        if name == "def" or name == "gdef":
            j += 1
            while j < len(nodes) and not isinstance(nodes[j], T.Group):
                j += 1
            return j + 1
        if name == "let":
            j = self._skip(nodes, j)
            j += 1
            j = self._skip(nodes, j)
            if j < len(nodes) and isinstance(nodes[j], Token) and nodes[j].src.startswith("="):
                j = self._skip(nodes, j + 1)
            return j + 1
        if name in _INCLUDES and (k := self._pdf_t(nodes, i, ctx, out)) is not None:
            return k
        if name in SKIP_ARGS:
            return self._skip_spec(nodes, j, SKIP_ARGS[name])
        if name in IGNORE:
            return j
        if name == "footnote":
            _, j = self._opt(nodes, j)
            arg, j = self._arg(nodes, j)
            self.counters.step("footnote")
            out.text(f'<span class="footnote">{self.inline(arg, ctx)}</span>')
            return j
        if name == "footnotemark":
            opt, j = self._opt(nodes, j)
            if opt is None:
                self.counters.step("footnote")
            num = src(opt) if opt is not None else self.counters.the("footnote")
            out.text(f'<sup class="footnotemark">{esc(num)}</sup>')
            return j
        if name == "footnotetext":
            _, j = self._opt(nodes, j)
            arg, j = self._arg(nodes, j)
            out.text(f'<span class="footnote">{self.inline(arg, ctx)}</span>')
            return j
        if name in CITE_CMDS:
            return self._cite(nodes, i, ctx, out)
        if name == "url":
            arg, j = self._arg(nodes, j)
            u = src(arg)
            out.text(f'<a class="url" href="{attr(u)}">{esc(u)}</a>')
            return j
        if name == "href":
            a, j = self._arg(nodes, j)
            b, j = self._arg(nodes, j)
            u = re.sub(r"\\([#%_&~$])", r"\1", src(a))
            out.text(f'<a class="url" href="{attr(u)}">{self.inline(b, ctx)}</a>')
            return j
        if name == "hypertarget":
            a, j = self._arg(nodes, j)
            b, j = self._arg(nodes, j)
            anchor = src(a)
            if anchor and anchor not in self.emitted_ids:
                self.emitted_ids.add(anchor)
                out.text(f'<span class="label-anchor" id="{attr(anchor)}"></span>')
            self._render(b or [], ctx, out)
            return j
        if name == "hyperlink":
            a, j = self._arg(nodes, j)
            b, j = self._arg(nodes, j)
            out.text(f'<a class="url" href="#{attr(src(a))}">{self.inline(b, ctx)}</a>')
            return j
        if name == "texorpdfstring":
            a, j = self._arg(nodes, j)
            _, j = self._arg(nodes, j)
            out.text(self.inline(a, ctx))
            return j
        if name in ("textcolor", "colorbox"):
            _, j = self._opt(nodes, j)
            _, j = self._arg(nodes, j)
            b, j = self._arg(nodes, j)
            out.text(f'<span class="{name}">{self.inline(b, ctx)}</span>')
            return j
        if name == "multicolumn":
            _, j = self._arg(nodes, j)
            _, j = self._arg(nodes, j)
            b, j = self._arg(nodes, j)
            out.text(self.inline(b, ctx))
            return j
        if name == "raisebox":
            j = self._skip_spec(nodes, j, "{[[")
            b, j = self._arg(nodes, j)
            out.text(self.inline(b, ctx))
            return j
        if name == "parbox":
            j = self._skip_spec(nodes, j, "[[[{")
            b, j = self._arg(nodes, j)
            out.text(f'<span class="parbox" style="display:inline-block;vertical-align:middle">'
                     f'{self.inline(b, ctx)}</span>')
            return j
        if name == "ensuremath":
            arg, j = self._arg(nodes, j)
            toks = flatten(arg or [])
            self._math(T.Math(False, None, toks, toks, t.file, t.line), ctx, out)
            return j
        if name == "includegraphics":
            _, j = self._star(nodes, j)
            _, j = self._opt(nodes, j)
            arg, j = self._arg(nodes, j)
            out.text(self._image(src(arg), t))
            return j
        if name in ("caption", "captionof"):
            kind = None
            if name == "captionof":
                _, j = self._star(nodes, j)
                k_arg, j = self._arg(nodes, j)
                kind = src(k_arg) or None
            _, j = self._opt(nodes, j)
            arg, j = self._arg(nodes, j)
            kind = kind or ctx.float_kind or "figure"
            self.counters.step(kind)
            num = self.counters.the(kind)
            self.target = Target("other", kind, num)
            out.blk(f'<figcaption><span class="caption-label">{kind.capitalize()} {num}</span>: '
                    f'{self.inline(arg, ctx)}</figcaption>')
            return j
        if name == "verb":
            return j

        # unknown command: show the source, consume directly attached arguments
        k = j
        while k < len(nodes) and (isinstance(nodes[k], T.Group) or (
                isinstance(nodes[k], Token) and nodes[k].is_char("[") and self._opt(nodes, k)[0] is not None)):
            k = k + 1 if isinstance(nodes[k], T.Group) else self._opt(nodes, k)[1]
        self.warn(t.file, t.line, f"unknown command \\{name} rendered as source")
        out.text(f'<span class="tex-unknown" title="{attr(chr(92) + name)} not supported">'
                 f"{esc(src(nodes[i:k]))}</span>")
        return k

    def _pdf_t(self, nodes: list, i: int, ctx: Ctx, out: Out) -> int | None:
        """\\input{x.pdf_t} / \\subimport*{dir/}{x.pdf_t}, left to render time by the loader. An xfig
        overlay (picture with \\put labels over a PDF) renders as its PDF drawing with the labels placed
        over it (_xfig); any other .pdf_t is TeX (several drawings, tikzcd, math) and is rendered."""
        t: Token = nodes[i]
        j = i + 1
        d_arg = None
        if t.value in ("import", "subimport"):
            _, j = self._star(nodes, j)
            d_arg, j = self._arg(nodes, j)
        f_arg, j = self._arg(nodes, j)
        name = src(f_arg).strip()
        if not name.endswith(".pdf_t"):
            return None
        rel = src(d_arg).strip() + name if d_arg is not None else name
        if t.value == "subimport" and t.file:
            rel = str(Path(t.file).parent / rel)
        rel = os.path.normpath(rel)
        path = self.root / rel if self.root is not None else None
        if path is None or os.path.isabs(rel) or rel.startswith("..") or not path.is_file():
            self.warn(t.file, t.line, f"\\{t.value}{{{name}}}: file not found, skipped")
            return j
        text = path.read_text(encoding="utf-8", errors="replace")
        if rel not in self.extra_files:
            self.extra_files.append(rel)
        if re.search(r"\\begin\{picture\}\(0,0\)", text):      # xfig: drawing, then \\put labels
            imgs = "".join(self._image(str(Path(rel).parent / m.group(1).strip()), t) for m in
                           re.finditer(r"\\includegraphics\s*(?:\[[^\]]*\])?\s*\{([^}]*)\}", text))
            out.text(self._xfig(text, imgs, rel, ctx))
            return j
        if self._pdft_depth > 4:
            return j
        self._pdft_depth += 1
        try:
            self._render(T.build(tokenize(text, rel), self.warnings), ctx, out)
        finally:
            self._pdft_depth -= 1
        return j

    def _xfig(self, text: str, imgs: str, rel: str, ctx: Ctx) -> str:
        """xfig's pdf_t: the PDF drawing under a picture (W,H)(x0,y0) of \\put labels. The PDF's page is
        the picture box, so each label sits at ((x-x0)/W, (y-y0)/H) of the image, its \\makebox
        alignment applied by a translate. A span (not <figure>): xfig drawings sit inside paragraphs
        and \\parbox spans, where a block element would break the HTML."""
        text = re.sub(r"(?<!\\)%[^\n]*", "", text)
        box = re.search(r"\\begin\{picture\}\(\s*([-\d.]+)\s*,\s*([-\d.]+)\s*\)"
                        r"\(\s*([-\d.]+)\s*,\s*([-\d.]+)\s*\)", text)
        if box is None:
            return imgs
        w, h, x0, y0 = (float(g) for g in box.groups())
        unit = re.search(r"\\setlength\{\\unitlength\}\{\s*([\d.]+)\s*sp\s*\}", text)
        pt = float(unit.group(1)) / 65536 if unit else 1.0

        def group(t: str, k: int) -> str:   # the balanced {...} whose "{" is at t[k-1]
            depth, start = 1, k
            while k < len(t) and depth:
                depth += {"{": 1, "}": -1}.get(t[k], 0) if t[k - 1] != "\\" else 0
                k += 1
            return t[start:k - 1]

        labels = []
        for m in re.finditer(r"\\put\s*\(\s*([-\d.]+)\s*,\s*([-\d.]+)\s*\)\s*\{", text[box.end():]):
            body = group(text, box.end() + m.end())
            angle = 0.0
            if rm := re.match(r"\s*\\rotatebox\s*(?:\[[^\]]*\])?\s*\{\s*([-\d.]+)\s*\}\s*\{", body):
                angle, body = float(rm.group(1)), group(body, rm.end())
            align = ""
            if mb := re.match(r"\s*\\makebox\s*\([^)]*\)\s*(?:\[([a-z]*)\])?\s*\{", body):
                align, body = mb.group(1) or "", group(body, mb.end())
            color = ""
            cm = re.search(r"\\color\s*(?:\[rgb\]\s*\{([^}]*)\}|\{([A-Za-z]+)\})", body)
            if cm:
                body = body[:cm.start()] + body[cm.end():]
                if cm.group(1):
                    rgb = [float(v) for v in cm.group(1).split(",")]
                    if any(rgb):
                        color = "rgb({})".format(",".join(str(round(255 * v)) for v in rgb))
                elif cm.group(2) != "black":
                    color = cm.group(2)
            body = re.sub(r"\\SetFigFont(?:\s*\{[^{}]*\}){5}|\\fontsize\s*\{[^{}]*\}\s*\{[^{}]*\}"
                          r"|\\(?:smash|normalfont|selectfont)(?![A-Za-z])", "", body)
            html_ = self.inline(T.build(tokenize(body, rel), self.warnings), ctx)
            # Baseline on the point (xfig \smash'es every label, so [t]/[b]/[c] all mean the baseline):
            # a 10em strut fixes the baseline 10em below the label's top, whatever the math's depth.
            left = (float(m.group(1)) - x0) / w * 100
            top = 100 - (float(m.group(2)) - y0) / h * 100
            tx = "-100%" if "r" in align else "0" if "l" in align else "-50%"
            style = f"left:{left:.2f}%;top:calc({top:.2f}% - 10em)"
            if angle:   # \rotatebox turns counterclockwise about the reference point
                style += f";transform-origin:0 10em;transform:rotate({-angle:g}deg) translateX({tx})"
            elif tx != "0":
                style += f";transform:translateX({tx})"
            if color:
                style += f";color:{color}"
            labels.append(f'<span class="xfig-label" data-align="{attr(align or "c")}" style="{style}">'
                          f'<span class="xfig-strut" style="display:inline-block;height:10em"></span>'
                          f'{html_}</span>')
        return (f'<span class="xfig" style="--w:{w * pt:.2f}pt;--h:{h * pt:.2f}pt">'
                f'{imgs}{"".join(labels)}</span>')

    def _skip_overlay(self, nodes: list, j: int) -> int:
        """beamer overlay specification <2-> after a command."""
        if j < len(nodes) and isinstance(nodes[j], Token) and nodes[j].kind == TEXT \
                and nodes[j].value.startswith("<"):
            t = nodes[j]
            end = t.value.find(">")
            if end > 0:
                rest = t.value[end + 1:]
                if rest:
                    nodes[j] = Token(TEXT, rest, rest, t.file, t.line)
                    return j
                return j + 1
        return j

    def _cite(self, nodes: list, i: int, ctx: Ctx, out: Out) -> int:
        t: Token = nodes[i]
        name = t.value
        _, j = self._star(nodes, i + 1)
        note, j = self._opt(nodes, j)
        note2, j = self._opt(nodes, j)
        arg, j = self._arg(nodes, j)
        keys = [k.strip() for k in src(arg).split(",") if k.strip()]
        for k in keys:
            self.bib.cite(k)
        pre = self.inline(note, ctx) if note2 is not None else ""
        post = self.inline(note2 if note2 is not None else note, ctx)
        bib = self.bib

        def link(key: str, text: str) -> str:
            if not bib.known(key):
                return esc(text)
            return f'<a class="cite-link" href="#bib-{attr(key)}">{esc(text)}</a>'

        pieces = []
        author_year = False
        for k in keys:
            parts = bib.parts(k)
            author_year = author_year or parts is not None
            if name in ("citeauthor", "Citeauthor"):
                pieces.append(link(k, parts[0] if parts else k))
            elif name in ("citeyear", "citeyearpar"):
                pieces.append(link(k, parts[1] if parts else k))
            elif name in TEXTUAL_CITES:
                pieces.append(link(k, f"{parts[0]} ({parts[1]})" if parts else f"[{bib.numeric(k)}]"))
            elif parts:
                pieces.append(link(k, f"{parts[0]} {parts[1]}"))
            else:
                pieces.append(link(k, bib.numeric(k)))
        body = ("; " if author_year else ", ").join(pieces)
        if name in TEXTUAL_CITES or name in ("citeauthor", "Citeauthor", "citeyear", "citealt",
                                              "citealp", "Citealt", "Citealp"):
            if post:
                body += f", {post}"
            if pre:
                body = f"{pre} {body}"
            if name == "citeyearpar":
                body = f"[{body}]"
        else:
            body = f"[{pre + ' ' if pre else ''}{body}{', ' + post if post else ''}]"
        out.text(f'<span class="cite">{body}</span>')
        return j

    def bibliography_html(self) -> str:
        """The list for \\bibliography / \\printbibliography: the cited .bib entries."""
        entries = self.bib.listed_entries()
        if not entries:
            return ""
        lis = []
        for e in entries:
            title = esc(e.get("title"))
            venue = esc(e.get("journal") or e.get("booktitle") or e.get("publisher") or e.get("school")
                        or e.get("howpublished") or e.get("eprint"))
            bits = [f'<span class="bib-label">[{esc(e.author_label())} {esc(e.year)}]</span>']
            if e.full_authors():
                bits.append(f'<span class="bib-authors">{esc(e.full_authors())}.</span>')
            if title:
                bits.append(f'<span class="bib-title">{title}.</span>')
            if venue:
                bits.append(f'<span class="bib-venue">{venue},</span>')
            bits.append(f'<span class="bib-year">{esc(e.year)}.</span>')
            lis.append(f'<li id="bib-{attr(e.key)}">{" ".join(bits)}</li>')
        return (f'<section class="bibliography"><h2 class="bibliography-title">References</h2>'
                f'<ul class="bib-list">{"".join(lis)}</ul></section>')

    def _maketitle(self, ctx: Ctx) -> str:
        d = self.decl
        parts = []
        if d.title:
            parts.append(f'<div class="title">{self.inline(T.build(d.title), ctx)}</div>')
        if d.authors:
            names = re.sub(r"\s+,", ",", ", ".join(self.inline(T.build(a), ctx) for a in d.authors))
            parts.append(f'<div class="author">{names}</div>')
        for af in d.affils:
            parts.append(f'<div class="affiliation">{self.inline(T.build(af), ctx)}</div>')
        if d.date is not None:
            date_html = self.inline(T.build(d.date), ctx)
            if date_html:
                parts.append(f'<div class="date">{date_html}</div>')
        return f'<header class="maketitle">{"".join(parts)}</header>' if parts else ""

    def _arg_follows(self, nodes: list, j: int) -> bool:
        """For letter accents (\\c, \\v, ...): only treat as accent when an argument follows."""
        return j < len(nodes) and (isinstance(nodes[j], T.Group) or (
            isinstance(nodes[j], Token) and nodes[j].kind == TEXT))

    def _expand_text_macro(self, nodes: list, i: int, ctx: Ctx, out: Out) -> int:
        t: Token = nodes[i]
        m = self.macros.macros[t.value]
        j = i + 1
        if m.spec is not None:
            return self._expand_spec_macro(nodes, i, m, ctx, out)
        args: list[list[Token]] = []
        if m.default is not None:
            opt, j = self._opt(nodes, j)
            args.append(flatten(opt) if opt is not None else m.default)
        while len(args) < m.nargs:
            a, j = self._arg(nodes, j)
            args.append(flatten(a or []))
        body = [b.at(t.file, t.line) for b in substitute(m.body, args)]
        expanded = self.macros.expand(body)
        self._render(T.build(expanded, self.warnings), replace(ctx, expanded=True), out)
        return j

    def _expand_spec_macro(self, nodes: list, i: int, m, ctx: Ctx, out: Out) -> int:
        """xparse-style macro in text: read its arguments from the flattened rest of the line,
        then map the consumed token count back onto the sibling nodes."""
        t: Token = nodes[i]
        rest = nodes[i + 1:]
        flat: list[Token] = []
        starts: list[int] = []
        for nd in rest:
            starts.append(len(flat))
            flat.extend(T.node_tokens(nd))
        orig = list(flat)
        args, k = read_macro_args(flat, 0, m)
        if k >= len(flat):
            j = len(nodes)
        else:
            ni = max(x for x in range(len(starts)) if starts[x] <= k)
            if starts[ni] == k:
                if flat[k] is not orig[k] and isinstance(rest[ni], Token):
                    nodes[i + 1 + ni] = flat[k]   # a text run was split by the argument reader
                j = i + 1 + ni
            else:
                j = i + 2 + ni
        body = [b.at(t.file, t.line) for b in instantiate(m, args)]
        self._render(T.build(self.macros.expand(body), self.warnings), replace(ctx, expanded=True), out)
        return j

    # ------------------------------------------------------------------ labels and refs
    def _label(self, name: str, ctx: Ctx, out: Out | None, tok: Token, target: Target | None = None,
               emit: bool = True) -> None:
        if not name:
            return
        if name in self.labels:
            self.warn(tok.file, tok.line, f"duplicate \\label{{{name}}} ignored")
            return
        tg = target or self.target
        owner = ctx.label_owner
        node_anchor = owner.id if isinstance(owner, Result) else None
        anchor = name
        if name in self.emitted_ids:
            pass   # already the id of its container (result section, heading, equation)
        elif emit and out is not None:
            out.text(f'<span class="label-anchor" id="{attr(name)}"></span>')
            self.emitted_ids.add(name)
        elif node_anchor:
            anchor = node_anchor
        kind = tg.kind if tg.kind in ("result", "equation", "section", "remark") else "other"
        self.labels[name] = Label(name, kind, tg.ref_type, tg.number, owner, anchor,
                                  tok.file, tok.line, tg.title_html)
        self.label_order.append(name)

    def _ref(self, nodes: list, i: int, ctx: Ctx, out: Out) -> int:
        t: Token = nodes[i]
        name = t.value
        star, j = self._star(nodes, i + 1)
        text_nodes = None
        if name == "hyperref":
            opt, j = self._opt(nodes, j)
            if opt is not None:
                labels = [src(opt)]
                text_nodes, j = self._arg(nodes, j)
            else:   # \hyperref{url}{category}{name}{text}
                for _ in range(3):
                    _, j = self._arg(nodes, j)
                text_nodes, j = self._arg(nodes, j)
                out.text(self.inline(text_nodes, ctx))
                return j
        elif name in ("crefrange", "Crefrange"):
            a, j = self._arg(nodes, j)
            b, j = self._arg(nodes, j)
            labels = [src(a), src(b)]
        else:
            a, j = self._arg(nodes, j)
            raw = src(a)
            labels = [x.strip() for x in raw.split(",")] if name in self.multi_ref else [raw]
            labels = [x for x in labels if x]
        # the text first: refs nested in it (\ref*) must be numbered before this one
        text_html_ = (self.inline(text_nodes, replace(ctx, in_hyperref=labels[0] if labels else ""))
                      if text_nodes is not None else None)
        ref = Ref(len(self.refs), name, labels, t.file, t.line, ctx.where, ctx.owner, star,
                  text_html_, nested_in=ctx.in_hyperref)
        self.refs.append(ref)
        out.text(ph("R", ref.idx))
        return j

    # ------------------------------------------------------------------ headings
    def _heading(self, nodes: list, i: int, ctx: Ctx, out: Out) -> int:
        t: Token = nodes[i]
        name = t.value
        level, tag = LEVELS[name]
        star, j = self._star(nodes, i + 1)
        _, j = self._opt(nodes, j)
        title, j = self._arg(nodes, j)
        numbered = (not star and level <= self.counters.value("secnumdepth")
                    and (name != "chapter" or self.mainmatter))
        number = ""
        if numbered:
            self.counters.step(name)
            number = self.counters.the(name)
        k = self._skip(nodes, j)
        label = None
        if k < len(nodes) and isinstance(nodes[k], Token) and nodes[k].is_cmd("label"):
            arg, k2 = self._arg(nodes, k + 1)
            label = src(arg) or None
            if label in self.labels or label in self.emitted_ids:
                label = None
            else:
                j = k2
        if label is None:
            self.auto_id += 1
            hid = f"auto-sec-{self.auto_id}"
        else:
            hid = label
        self.emitted_ids.add(hid)
        hctx = replace(ctx, where="heading")
        title_html = self.inline(title, hctx)
        ref_type = "appendix" if (name == "chapter" and self.in_appendix) else name
        if numbered:
            self.target = Target("section", ref_type, number, title_html)
        else:   # LaTeX keeps the previous \@currentlabel for unnumbered headings
            self.target = Target(self.target.kind, self.target.ref_type, self.target.number, title_html)
        if label is not None:
            self._label(label, ctx, None, t)
        if name == "chapter":
            self.cur_chapter = number
            self.cur_section = ("", "")
            self.last_result = None
        elif name == "section":
            self.cur_section = (number, title_html)
            self.last_result = None
        elif name == "part":
            self.last_result = None
        dn = f' data-number="{attr(number)}"' if number else ""
        out.blk(f'<{tag} class="{name}" id="{attr(hid)}"{dn}>{title_html}</{tag}>')
        return j

    # ------------------------------------------------------------------ environments
    def _env(self, env: T.Env, ctx: Ctx, out: Out) -> None:
        name = env.name
        if name == "document":
            self._render(env.children, ctx, out)
        elif name in self.decl.ignore_envs:
            out.blk(f'<pre class="tex-unknown env-{css_name(name)}">{esc(src([env]))}</pre>')
        elif name in self.decl.theorems:
            tt = self.decl.theorems[name]
            if tt.is_node:
                self._result(env, ctx, out)
            else:
                self._remark(env, ctx, out)
        elif name == "proof":
            self._proof(env, ctx, out)
        elif name in self.decl.callouts:
            self._callout(env, self.decl.callouts[name], ctx, out)
        elif name == "list":   # \begin{list}{label}{settings}: an itemize with a custom marker
            children = list(env.children)
            j = self._skip_spec(children, 0, "{{")
            self._list(T.Env("itemize", children[j:], env.toks, env.body, env.file, env.line), ctx, out)
        elif name in ("enumerate", "itemize", "description", "compactenum", "compactitem"):
            self._list(env, ctx, out)
        elif name == "abstract":
            out.blk(f'<section class="abstract"><div class="abstract-title">Abstract</div>'
                    f'{self.block(env.children, ctx)}</section>')
        elif name in ("quote", "quotation"):
            out.blk(f'<blockquote class="{name}">{self.block(env.children, ctx)}</blockquote>')
        elif name == "frame":
            children = list(env.children)
            j = self._skip_overlay(children, 0)
            _, j = self._opt(children, j)
            title_html = ""
            k = self._skip(children, j)
            if k < len(children) and isinstance(children[k], T.Group):
                title_html = f'<h4 class="frametitle">{self.inline(children[k].children, ctx)}</h4>'
                j = k + 1
            out.blk(f'<section class="frame">{title_html}{self.block(children[j:], ctx)}</section>')
        elif name in ("frontmatter", "keyword", "keywords", "sloppypar", "spacing", "singlespace",
                      "onehalfspace", "doublespace", "adjustwidth", "landscape", "samepage", "multicols",
                      "multicols*", "otherlanguage", "otherlanguage*", "linenumbers", "refsection",
                      "titlepage", "acknowledgments", "acknowledgements", "acks"):
            children = list(env.children)
            j = self._skip_spec(children, 0, "[{" if name in ("multicols", "multicols*", "otherlanguage",
                                                             "otherlanguage*", "spacing", "adjustwidth") else "")
            if name == "adjustwidth":
                j = self._skip_spec(children, j, "{")
            out.blk(f'<div class="{css_name(name)}">{self.block(children[j:], ctx)}</div>')
        elif name in ("center", "flushleft", "flushright", "verse", "minipage", "small", "footnotesize"):
            children = env.children
            if name == "minipage":
                j = self._skip_spec(list(children), 0, "[[[{")
                children = children[j:]
            out.blk(f'<div class="{name}">{self.block(children, ctx)}</div>')
        elif name.rstrip("*") in ("figure", "table", "wrapfigure"):
            kind = "table" if name.startswith("table") else "figure"
            children = list(env.children)
            _, j = self._opt(children, 0)
            saved = self.target
            body = self.block(children[j:], replace(ctx, float_kind=kind))
            self.target = saved
            out.blk(f'<figure class="{kind}">{body}</figure>')
        elif name in ("tabular", "tabular*", "tabularx", "array", "longtable"):
            out.blk(self._tabular(env, ctx))
        elif name == "bibchapter":   # amsrefs
            children = list(env.children)
            title, j = self._opt(children, 0)
            head = self.inline(title, ctx) if title else "Bibliography"
            out.blk(f'<section class="bibliography"><h2 class="bibliography-title">{head}</h2>'
                    f'{self.block(children[j:], ctx)}</section>')
        elif name == "biblist":
            out.blk(self._amsrefs(env, ctx))
        elif name in ("verbatim", "verbatim*", "Verbatim", "lstlisting", "minted"):
            body = "".join(t.value for t in env.children if isinstance(t, Token) and t.kind == VERB)
            if name in ("Verbatim", "lstlisting", "minted"):
                body = re.sub(r"\A[ \t]*\[[^\]\n]*\]", "", body)      # [options]
            if name == "minted":
                body = re.sub(r"\A[ \t]*\{[^}\n]*\}", "", body)        # {language}
            out.blk(f'<pre class="verbatim">{esc(body.strip(chr(10)))}</pre>')
        elif name == "comment":
            pass
        elif name in OPAQUE_ENVS:
            fallback = f'<pre class="tex-unknown env-{css_name(name)}">{esc(src([env]))}</pre>'
            if self.tikz_enabled and name in TIKZ_ENVS:
                self.tikz_items.append(TikzItem(join(env.toks).strip(), name, env.file, env.line, fallback))
                out.blk(ph("T", len(self.tikz_items) - 1))
            else:
                self.warn(env.file, env.line, f"environment {name} is not rendered; shown as source")
                out.blk(fallback)
        elif name == "thebibliography":
            out.blk(self._bibliography(env, ctx))
        elif name in self.decl.user_envs:
            ue = self.decl.user_envs[name]
            children = list(env.children)
            j = 0
            if ue.has_optional:
                _, j = self._opt(children, j)
            for _ in range(ue.nargs - (1 if ue.has_optional else 0)):
                _, j = self._arg(children, j)
            out.blk(f'<div class="env env-{css_name(name)}">{self.block(children[j:], ctx)}</div>')
        else:
            self.warn(env.file, env.line, f"unknown environment {name}: body rendered as text")
            children = list(env.children)
            title, j = self._opt(children, 0)
            head = f'<div class="env-title">{self.inline(title, ctx)}</div>' if title else ""
            out.blk(f'<div class="env-unknown env-{css_name(name)}">{head}'
                    f'{self.block(children[j:], ctx)}</div>')

    def _first_label(self, nodes: list) -> str | None:
        for k, nd in enumerate(nodes):
            if isinstance(nd, Token) and nd.is_cmd("label"):
                arg, _ = self._arg(list(nodes), k + 1)
                return src(arg) or None
            if isinstance(nd, (T.Group, T.Env)):
                found = self._first_label(nd.children)
                if found:
                    return found
            if isinstance(nd, T.Math):
                for m, tk in enumerate(nd.tokens):
                    if tk.is_cmd("label"):
                        arg, _ = read_argument(list(nd.tokens), m + 1)
                        return join(arg or []).strip() or None
        return None

    def _body_tex(self, body: list) -> str:
        """Raw source of an environment body, without a leading \\label."""
        k = self._skip(body, 0, par=True)
        if k < len(body) and isinstance(body[k], Token) and body[k].is_cmd("label"):
            _, k = self._arg(list(body), k + 1)
            body = body[k:]
        return src(body)

    def _thm_head(self, env: T.Env, tt: TheoremType) -> tuple[list | None, list, str | None]:
        """(title nodes, body nodes, label given as an argument) of a theorem-like environment.
        tcolorbox theorems take [options]{title}{label}; the label becomes prefix:label."""
        children = list(env.children)
        if tt.tcb_prefix is None:
            title, j = self._opt(children, 0)
            return title, children[j:], None
        _, j = self._opt(children, 0)
        title, j = self._arg(children, j)
        lab, j = self._arg(children, j)
        label = src(lab) if lab else ""
        if label and tt.tcb_prefix:
            label = f"{tt.tcb_prefix}:{label}"
        return (title if title and src(title) else None), children[j:], label or None

    def _result(self, env: T.Env, ctx: Ctx, out: Out) -> None:
        tt = self.decl.theorems[env.name]
        title, body, arg_label = self._thm_head(env, tt)
        self.counters.step(tt.counter)
        number = self.counters.the(tt.counter)
        first = arg_label or self._first_label(body)
        rid = first if first and first not in self.labels and first not in self.emitted_ids else None
        unlabeled = first is None
        if rid is None:
            rid = f"{env.name}-{number}"
            if rid in self.emitted_ids:
                rid = f"{rid}-{len(self.results)}"
        self.emitted_ids.add(rid)
        res = Result(rid, env.name, number, src(title), "", self._body_tex(body), "", unlabeled,
                     env.file, env.line, self.cur_chapter, self.cur_section[0], self.cur_section[1])
        self.results.append(res)
        rctx = replace(ctx, where="statement", owner=res, label_owner=res)
        name_html = self.inline(title, rctx) if title else ""
        self.target = Target("result", env.name, number, name_html)
        if arg_label:
            self._label(arg_label, rctx, None, Token(CMD, "label", "", env.file, env.line))
        body_html = self.block(body, rctx)
        res.name_html = f"<span>{name_html}</span>" if title else ""
        res.statement_html = f'<div class="statement">{body_html}</div>'
        self.last_result = res
        name_span = f' <span class="result-name">({name_html})</span>' if title else ""
        out.blk(
            f'<section class="result result-{css_name(env.name)}" id="{attr(rid)}" '
            f'data-node-id="{attr(rid)}" data-type="{attr(env.name)}" data-number="{attr(number)}">'
            f'<header class="result-header"><span class="result-kind">{esc(tt.display)}</span> '
            f'<span class="result-number">{esc(number)}</span>{name_span}</header>'
            f'<div class="result-body">{body_html}</div></section>')

    def _remark(self, env: T.Env, ctx: Ctx, out: Out) -> None:
        tt = self.decl.theorems[env.name]
        title, body, arg_label = self._thm_head(env, tt)
        number = ""
        if tt.numbered:
            self.counters.step(tt.counter)
            number = self.counters.the(tt.counter)
        first = arg_label or self._first_label(body)
        rid = first if first and first not in self.labels and first not in self.emitted_ids else None
        if rid:
            self.emitted_ids.add(rid)
        rctx = replace(ctx, where="remark")
        name_html = self.inline(title, rctx) if title else ""
        self.target = Target("remark", env.name, number, name_html)
        if arg_label:
            self._label(arg_label, rctx, None, Token(CMD, "label", "", env.file, env.line))
        body_html = self.block(body, rctx)
        head = f'<span class="remark-kind">{esc(tt.display)}</span>'
        if number:
            head += f' <span class="remark-number">{esc(number)}</span>'
        if title:
            head += f' <span class="remark-name">({name_html})</span>'
        head += "."
        if body_html.startswith("<p>"):
            body_html = f"<p>{head} {body_html[3:]}"
        else:
            body_html = f"<p>{head}</p>{body_html}"
        id_attr = f' id="{attr(rid)}"' if rid else ""
        out.blk(f'<div class="remark remark-{css_name(env.name)}"{id_attr}>{body_html}</div>')

    def _proof(self, env: T.Env, ctx: Ctx, out: Out) -> None:
        children = list(env.children)
        title, j = self._opt(children, 0)
        body = children[j:]
        explicit = None
        for k, nd in enumerate(title or []):
            if isinstance(nd, Token) and nd.kind == CMD and nd.value in self.ref_cmds:
                _, k2 = self._star(list(title), k + 1)
                if nd.value == "hyperref":
                    a, _ = self._opt(list(title), k2)
                else:
                    a, _ = self._arg(list(title), k2)
                explicit = (src(a).split(",")[0].strip() or None) if a else None
                break
        pr = Proof(len(self.proofs), self.last_result, explicit, env.file, env.line)
        self.proofs.append(pr)
        pctx = replace(ctx, where="proof", owner=pr, label_owner=pr, proof=pr)
        header = "Proof."
        if title:
            header = self.inline(title, replace(pctx, where="proof-title"))
            if not header.rstrip().endswith("."):
                header += "."
        body_html = self.block(body, pctx)
        if not pr.qed_placed:
            if body_html.endswith("</p>"):
                body_html = body_html[:-4] + ' <span class="qed">□</span></p>'
            else:
                body_html += '<span class="qed">□</span>'
        pr.tex = src(body)
        pr.html = f'<div class="proof-body">{body_html}</div>'
        out.blk(f'<div class="proof" data-for="{ph("P", pr.idx)}"><div class="proof-header">{header}</div>'
                f"{pr.html}</div>")

    def _callout(self, env: T.Env, co: Callout, ctx: Ctx, out: Out) -> None:
        children = list(env.children)
        j = 0
        args: list[list | None] = []
        if co.has_optional:
            opt, j = self._opt(children, j)
            args.append(opt)
        while len(args) < co.nargs:
            a, j = self._arg(children, j)
            args.append(a)
        cctx = replace(ctx, where=env.name)
        title_html = self._callout_title(co, args, cctx)
        body_html = self.block(children[j:], cctx)
        out.blk(f'<aside class="callout callout-{css_name(env.name)}">'
                f'<div class="callout-title">{title_html}</div>{body_html}</aside>')

    def _callout_title(self, co: Callout, args: list, ctx: Ctx) -> str:
        arg_html = [self.inline(a, ctx) if a else "" for a in args]
        first = arg_html[0] if arg_html else ""
        toks = co.title
        if toks is None:
            prefix = co.name.capitalize()
            return f"{prefix}: {first}" if first else prefix
        cut = next((k for k, tk in enumerate(toks) if tk.kind == CMD and tk.value.startswith("if")), None)
        if cut is not None:
            prefix = self.inline(T.build(toks[:cut]), ctx) or co.name.capitalize()
            return f"{prefix}: {first}" if first else prefix
        if any(tk.kind == PARAM for tk in toks):
            arg_toks = [flatten(a or []) for a in args]
            return self.inline(T.build(substitute(toks, arg_toks)), ctx)
        prefix = self.inline(T.build(toks), ctx) or co.name.capitalize()
        return f"{prefix}: {first}" if first else prefix

    _ENUM_TYPES = {"alph": "a", "Alph": "A", "roman": "i", "Roman": "I", "arabic": "1"}
    _DEFAULT_LABELS = ["\\arabic*.", "(\\alph*)", "\\roman*.", "\\Alph*."]   # LaTeX enumerate levels 1-4
    _COUNTER_RE = re.compile(r"\\(alph|Alph|roman|Roman|arabic)\*")

    def _list(self, env: T.Env, ctx: Ctx, out: Out) -> None:
        children = list(env.children)
        opt, j = self._opt(children, 0)
        name = env.name
        ordered = name in ("enumerate", "compactenum")
        depth = ctx.enum_depth + 1 if ordered else ctx.enum_depth
        lctx = replace(ctx, enum_depth=depth)
        items: list[list] = []      # body nodes of each \item (content before the first is dropped)
        for nd in children[j:]:
            if isinstance(nd, Token) and nd.is_cmd("item"):
                items.append([])
            elif items:
                items[-1].append(nd)
        items = [body[self._skip_overlay(body, 0):] for body in items]   # beamer \item<2->
        if not ordered:
            parts = []
            for body in items:
                custom, b = self._opt(body, 0)
                inner = self._item_body(body[b:], lctx)
                if name == "description":
                    parts.append(f"<dt>{self.inline(custom, lctx)}</dt><dd>{inner}</dd>")
                elif custom is not None:
                    parts.append(f'<li class="custom-label"><span class="item-label">'
                                 f"{self.inline(custom, lctx)}</span> {inner}</li>")
                else:
                    parts.append(f"<li>{inner}</li>")
            tag = "dl" if name == "description" else "ul"
            out.blk(f'<{tag} class="{"description" if tag == "dl" else "itemize"}">{"".join(parts)}</{tag}>')
            return
        # enumerate: every <li> carries its fully rendered marker in data-label
        kv = _keyvals(flatten(opt or []))
        template = join(kv["label"]).strip() if kv.get("label") else ""
        if not self._COUNTER_RE.search(template):
            template = self._DEFAULT_LABELS[min(depth, 4) - 1]
        start_txt = join(kv.get("start") or []).strip()
        start_num = int(start_txt) if start_txt.isdigit() else 1
        style = self._COUNTER_RE.search(template).group(1)
        cls = "enum enum-labeled"
        wrap = self._COUNTER_RE.sub("*", self._plain_label(template))
        if wrap.startswith("(") and wrap.endswith(")"):
            cls += " enum-paren"
        elif wrap.endswith(")"):
            cls += " enum-rparen"
        attrs = f' type="{self._ENUM_TYPES[style]}"'
        if start_num != 1:
            attrs += f' start="{start_num}"'
        attrs += f' data-label-template="{attr(wrap)}"'
        parts = []
        n = start_num
        for body in items:
            custom, b = self._opt(body, 0)
            body = body[b:]
            saved = self.target
            if custom is None:
                marker = self._item_label(n, template)
                n += 1   # \item[..] does not step the counter
                li_attrs = f' data-label="{attr(marker)}"'
                self.target = Target("other", "item", marker)
                head = ""
            else:
                label_html = self.inline(custom, lctx)
                text = re.sub(r"<[^>]+>", "", label_html)
                if PH_OPEN in text:   # label contains math: keep it as rendered HTML
                    li_attrs = ' class="custom-label" data-label=""'
                    head = f'<span class="item-label">{label_html}</span> '
                else:
                    li_attrs = f' class="custom-label" data-label="{attr(html.unescape(text))}"'
                    head = ""
            inner = self._item_body(body, lctx)
            self.target = saved
            parts.append(f"<li{li_attrs}>{head}{inner}</li>")
        out.blk(f'<ol class="{cls}"{attrs}>{"".join(parts)}</ol>')

    def _item_body(self, body: list, ctx: Ctx) -> str:
        inner = self.block(body, ctx)
        if inner.startswith("<p>") and inner.endswith("</p>") and inner.count("<p>") == 1:
            inner = inner[3:-4]
        return inner

    @staticmethod
    def _plain_label(template: str) -> str:
        """Drop formatting commands and braces from an enumitem label, keep counters and text."""
        t = re.sub(r"\\(?!(alph|Alph|roman|Roman|arabic)\*)[A-Za-z]+\s*", "", template)
        return t.replace("{", "").replace("}", "").replace("~", " ").strip()

    def _item_label(self, n: int, template: str) -> str:
        def fmt(m: re.Match) -> str:
            style = m.group(1)
            return {"alph": chr(96 + n) if 1 <= n <= 26 else str(n),
                    "Alph": chr(64 + n) if 1 <= n <= 26 else str(n),
                    "roman": _roman(n), "Roman": _roman(n).upper(), "arabic": str(n)}[style]
        return self._COUNTER_RE.sub(fmt, self._plain_label(template))

    _RULES = {"hline": "", "toprule": "[", "midrule": "[", "bottomrule": "[", "cline": "{",
              "cmidrule": "[{", "hhline": "{", "specialrule": "{{{", "addlinespace": "["}

    def _tabular(self, env: T.Env, ctx: Ctx) -> str:
        children = list(env.children)
        j = 0
        if env.name in ("tabular*", "tabularx"):
            _, j = self._arg(children, j)
        _, j = self._opt(children, j)
        spec, j = self._arg(children, j)
        ncols = _col_count(src(spec))
        rows: list[tuple[list[list], bool]] = []     # (cells, rule above)
        cur: list[list] = [[]]
        above = False
        k = j
        while k < len(children):
            nd = children[k]
            if isinstance(nd, Token) and (nd.is_cmd("\\") or nd.is_cmd("tabularnewline")):
                rows.append((cur, above))
                cur, above = [[]], False
                _, k = self._star(children, k + 1)
                _, k = self._opt(children, k)
                continue
            if isinstance(nd, Token) and nd.is_char("&"):
                cur.append([])
            elif isinstance(nd, Token) and nd.kind == CMD and nd.value in self._RULES:
                if nd.value != "addlinespace" and not any(
                        not (isinstance(x, Token) and x.kind in (WS, PAR)) for c in cur for x in c):
                    above = True
                k = self._skip_spec(children, k + 1, self._RULES[nd.value])
                if nd.value == "cmidrule":   # \cmidrule(lr){2-3}
                    k = self._skip_paren(children, k)
                continue
            else:
                cur[-1].append(nd)
            k += 1
        rows.append((cur, above))
        html_rows: list[str] = []
        for cells, rule in rows:
            if not any(self.inline(c, ctx).strip() for c in cells):
                if rule and html_rows:   # trailing \hline after the last \\
                    html_rows[-1] = html_rows[-1].replace("<tr>", '<tr class="rule-below">', 1) \
                        .replace('<tr class="rule-above">', '<tr class="rule-above rule-below">', 1)
                continue
            tds = []
            for c in cells:
                c = list(c)
                m = self._skip(c, 0)
                if m < len(c) and isinstance(c[m], Token) and c[m].is_cmd("multicolumn"):
                    n_arg, m = self._arg(c, m + 1)
                    _, m = self._arg(c, m)
                    body, m = self._arg(c, m)
                    span = src(n_arg)
                    span_attr = f' colspan="{attr(span)}"' if span.isdigit() and span != "1" else ""
                    tds.append(f"<td{span_attr}>{self.inline((body or []) + c[m:], ctx)}</td>")
                else:
                    tds.append(f"<td>{self.inline(c, ctx)}</td>")
            cls = ' class="rule-above"' if rule else ""
            html_rows.append(f"<tr{cls}>" + "".join(tds) + "</tr>")
        cols = f' data-cols="{ncols}"' if ncols else ""
        return f'<table class="tabular"{cols}><tbody>{"".join(html_rows)}</tbody></table>'

    @staticmethod
    def _skip_paren(nodes: list, k: int) -> int:
        if k < len(nodes) and isinstance(nodes[k], Token) and nodes[k].kind == TEXT \
                and nodes[k].value.startswith("("):
            t = nodes[k]
            e = t.value.find(")")
            if e >= 0:
                rest = t.value[e + 1:]
                if rest:
                    nodes[k] = Token(TEXT, rest, rest, t.file, t.line)
                    return k
                return k + 1
        return k

    def _bibliography(self, env: T.Env, ctx: Ctx) -> str:
        children = list(env.children)
        _, j = self._arg(children, 0)
        items: list[tuple[str, list]] = []
        k = j
        while k < len(children):
            nd = children[k]
            if isinstance(nd, Token) and nd.is_cmd("bibitem"):
                _, k = self._opt(children, k + 1)
                key, k = self._arg(children, k)
                items.append((src(key), []))
                continue
            if items:
                items[-1][1].append(nd)
            k += 1
        lis = []
        for key, body in items:
            item = self.bib.items.get(key)
            label = (f"{item.author} {item.year}" if item and item.author
                     else self.bib.numeric(key)) if item else key
            lis.append(f'<li id="bib-{attr(key)}"><span class="bib-label">[{esc(label)}]</span> '
                       f'{self.inline(body, ctx)}</li>')
        return (f'<section class="bibliography"><h2 class="bibliography-title">References</h2>'
                f'<ol class="bib-list">{"".join(lis)}</ol></section>')

    def _amsrefs(self, env: T.Env, ctx: Ctx) -> str:
        """amsrefs `\\begin{biblist} \\bib{key}{type}{author={..}, title={..}, ..} ...`."""
        children = list(env.children)
        _, k = self._opt(children, 0)
        lis = []
        while k < len(children):
            nd = children[k]
            if not (isinstance(nd, Token) and nd.is_cmd("bib")):
                k += 1
                continue
            key, k = self._arg(children, k + 1)
            _, k = self._arg(children, k)
            body, k = self._arg(children, k)
            fields: list[tuple[str, list]] = []
            pending = None
            for f in body or []:
                if isinstance(f, Token) and f.kind == TEXT:
                    m = re.search(r"([A-Za-z]+)\s*=\s*$", f.value)
                    pending = m.group(1).lower() if m else pending
                elif isinstance(f, T.Group) and pending:
                    fields.append((pending, f.children))
                    pending = None
            key_s = src(key).strip()
            authors = [self.inline(v, ctx) for n, v in fields if n in ("author", "editor")]
            title = next((self.inline(v, ctx) for n, v in fields if n == "title"), "")
            rest = [self.inline(v, ctx) + (" ed." if n == "edition" else "") for n, v in fields
                    if n not in ("author", "editor", "title", "date", "review", "label", "language")]
            date_s = next((self.inline(v, ctx) for n, v in fields if n == "date"), "")
            def stop(h: str) -> str:   # "Sherbert, Donald R." takes no second period
                return "" if re.sub(r"<[^>]+>", "", h).rstrip()[-1:] in (".", "?", "!") else "."

            bits = [f'<span class="bib-label">[{esc(key_s)}]</span>']
            if authors:
                names = " and ".join(authors)
                bits.append(f'<span class="bib-authors">{names}{stop(names)}</span>')
            if title:
                bits.append(f'<span class="bib-title"><em>{title}</em>{stop(title)}</span>')
            if rest:
                bits.append(f'<span class="bib-venue">{", ".join(rest)}{"," if date_s else "."}</span>')
            if date_s:
                bits.append(f'<span class="bib-year">{date_s}.</span>')
            lis.append(f'<li id="bib-{attr(key_s)}">{" ".join(bits)}</li>')
        return f'<ul class="bib-list">{"".join(lis)}</ul>'

    def _image(self, path: str, tok: Token) -> str:
        if self.root is None:
            return f'<img class="graphic" src="{attr(path)}" alt="">'
        dirs = [""] + self.decl.graphicspath
        if tok.file.endswith(".pdf_t"):          # \\includegraphics inside an imported .pdf_t
            dirs.insert(0, str(Path(tok.file).parent))
        for d in dirs:
            for ext in ("", ".png", ".jpg", ".jpeg", ".svg", ".gif", ".pdf"):
                rel = str(Path(d) / (path + ext)) if d else path + ext
                if (self.root / rel).is_file():
                    if rel.lower().endswith(".pdf"):    # browsers do not show PDFs in <img>: SVG via build
                        if rel not in self._pdf_index:
                            self._pdf_index[rel] = len(self.pdf_figures)
                            self.pdf_figures.append(rel)
                        return ph("G", self._pdf_index[rel])
                    if rel not in self.images:
                        self.images.append(rel)
                    return f'<img class="graphic" src="data/assets/{attr(rel)}" alt="">'
        self.warn(tok.file, tok.line, f"\\includegraphics{{{path}}}: file not found")
        return f'<span class="tex-unknown" title="image not found">[image: {esc(path)}]</span>'

    # ------------------------------------------------------------------ math
    def _math_ph(self, tex: str, display: bool, raw: str, file: str, line: int) -> str:
        key = (tex, display)
        idx = self._math_index.get(key)
        if idx is None:
            idx = len(self.math)
            self._math_index[key] = idx
            self.math.append(MathItem(tex, display, raw, file, line))
        return ph("M", idx)

    def _math_refs(self, toks: list[Token], ctx: Ctx) -> list[Token]:
        """Replace ref commands inside math by placeholders (resolved to \\href later)."""
        if not any(t.kind == CMD and t.value in self.ref_cmds for t in toks):
            return toks
        toks = list(toks)
        out: list[Token] = []
        text_depths: list[int] = []
        depth = 0
        pending_text = False
        i = 0
        while i < len(toks):
            t = toks[i]
            if t.kind == SPECIAL and t.value == "{":
                depth += 1
                if pending_text:
                    text_depths.append(depth)
                    pending_text = False
            elif t.kind == SPECIAL and t.value == "}":
                if text_depths and text_depths[-1] == depth:
                    text_depths.pop()
                depth -= 1
            elif t.kind == CMD and t.value in MATH_TEXT_CMDS:
                pending_text = True
            elif t.kind == CMD and t.value in self.ref_cmds:
                j = i + 1
                star = False
                if j < len(toks) and toks[j].kind == TEXT and toks[j].value.startswith("*"):
                    star = True
                    if len(toks[j].value) == 1:
                        j += 1
                    else:
                        toks[j] = Token(TEXT, toks[j].value[1:], toks[j].value[1:], toks[j].file, toks[j].line)
                text_html_ = None
                if t.value == "hyperref":
                    opt, j = read_optional(toks, j)
                    txt, j = read_argument(toks, j)
                    labels = [join(opt or []).strip()]
                    text_html_ = join(self._math_refs(txt or [], replace(ctx, in_hyperref=labels[0])))
                elif t.value in ("crefrange", "Crefrange"):
                    a, j = read_argument(toks, j)
                    b, j = read_argument(toks, j)
                    labels = [join(a or []).strip(), join(b or []).strip()]
                else:
                    a, j = read_argument(toks, j)
                    raw = join(a or []).strip()
                    labels = [x.strip() for x in raw.split(",") if x.strip()] if t.value in self.multi_ref else [raw]
                ref = Ref(len(self.refs), t.value, labels, t.file, t.line, ctx.where, ctx.owner, star,
                          text_html_, in_math=True,
                          math_text_mode=bool(text_depths) or ctx.in_hyperref is not None,
                          nested_in=ctx.in_hyperref)
                self.refs.append(ref)
                p = ph("Q", ref.idx)
                out.append(Token(TEXT, p, p, t.file, t.line))
                i = j
                continue
            out.append(t)
            i += 1
        return out

    def _math(self, m: T.Math, ctx: Ctx, out: Out) -> None:
        toks = self.macros.expand(m.tokens)
        if m.display and self._diagram_in_math(m, toks, out):
            return
        if any(t.kind == CMD and t.value in ("ensuremath", "xspace") for t in toks):
            toks = [t for t in toks if not (t.kind == CMD and t.value in ("ensuremath", "xspace"))]
        if any(t.kind == CMD and t.value in _MATH_NOOPS for t in toks):
            toks = _strip_math_noops(toks)
        toks = self._math_refs(toks, ctx)
        raw = join(m.toks)
        if not m.display:
            toks, labels, _, _, _ = self._line_info(toks)
            for lab, tk in labels:
                self._label(lab, ctx, out, tk)
            tex = join(toks).strip()
            out.text(self._math_ph(tex, False, raw, m.file, m.line))
            return
        env = m.env if m.env not in (None, "displaymath") else None
        base = env.rstrip("*") if env else None
        starred = env is None or env.endswith("*")
        lines = self._split_lines(toks) if base in MULTILINE_MATH else [(toks, [])]
        new_lines: list[tuple[list[Token], list[Token]]] = []
        labels_out: list[tuple[str, Token, Target]] = []
        numbers: list[str] = []
        qed = False
        infos = [self._line_info(lt) for lt, _ in lines]
        whole = base in ("equation", "multline") or base is None
        if whole:
            all_labels = [lab for info in infos for lab in info[1]]
            tag = next((info[2] for info in infos if info[2] is not None), None)
            notag = any(info[3] for info in infos)
            qed = any(info[4] for info in infos)
            number = None
            if tag is not None:
                number = tag
            elif not starred and not notag:
                self.counters.step("equation")
                number = self.counters.the("equation")
                infos[-1] = (infos[-1][0] + [Token(TEXT, f"\\tag{{{number}}}", f"\\tag{{{number}}}", m.file, m.line)],
                             *infos[-1][1:])
            if number is not None:
                numbers.append(number)
            tg = Target("equation", "equation", number) if number is not None else self.target
            labels_out += [(lab, tk, tg) for lab, tk in all_labels]
            new_lines = [(info[0], sep) for info, (_, sep) in zip(infos, lines)]
        else:
            for n_line, (info, (_, sep)) in enumerate(zip(infos, lines)):
                ltoks, labs, tag, notag, q = info
                qed = qed or q
                empty = all(x.kind in (WS, PAR) for x in ltoks)
                number = None
                if tag is not None:
                    number = tag
                elif not starred and not notag and not (empty and n_line == len(lines) - 1):
                    self.counters.step("equation")
                    number = self.counters.the("equation")
                    ltoks = ltoks + [Token(TEXT, f"\\tag{{{number}}}", f"\\tag{{{number}}}", m.file, m.line)]
                if number is not None:
                    numbers.append(number)
                tg = Target("equation", "equation", number) if number is not None else self.target
                labels_out += [(lab, tk, tg) for lab, tk in labs]
                new_lines.append((ltoks, sep))
        body = join([x for lt, sep in new_lines for x in lt + sep]).strip()
        if env:
            tex = f"\\begin{{{env}}}{body}\\end{{{env}}}"
        else:
            tex = body
        div_id = ""
        anchors = ""
        for lab, tk, tg in labels_out:
            if lab in self.labels:
                self.warn(tk.file, tk.line, f"duplicate \\label{{{lab}}} ignored")
                continue
            if not div_id and lab not in self.emitted_ids:
                div_id = lab
                self.emitted_ids.add(lab)
            elif lab not in self.emitted_ids:
                anchors += f'<span class="label-anchor eq-anchor" id="{attr(lab)}"></span>'
                self.emitted_ids.add(lab)
            self._label(lab, ctx, None, tk, target=tg, emit=False)
        qed_html = ""
        if qed and ctx.proof is not None:
            ctx.proof.qed_placed = True
            qed_html = '<span class="qed">□</span>'
        id_attr = f' id="{attr(div_id)}"' if div_id else ""
        dn = f' data-number="({attr(numbers[0])})"' if numbers else ""
        out.blk(f'{anchors}<div class="equation"{id_attr}{dn}>'
                f'{self._math_ph(tex, True, raw, m.file, m.line)}{qed_html}</div>')

    def _diagram_in_math(self, m: T.Math, toks: list[Token], out: Out) -> bool:
        """tikz-cd written inside \\[..\\] / equation: a picture, not MathJax input."""
        k = next((k for k, t in enumerate(toks) if t.is_cmd("begin") and k + 2 < len(toks)
                  and toks[k + 2].value == "tikzcd"), None)
        if k is None:
            return False
        e = next((e for e in range(len(toks) - 1, k, -1) if toks[e].is_cmd("end")), None)
        if e is None:
            return False
        picture = join(toks[k:e + 4]).strip()
        for lab, tk in self._line_info(toks)[1]:
            self._label(lab, Ctx(), out, tk)
        fallback = f'<pre class="tex-unknown env-tikzcd">{esc(join(m.toks))}</pre>'
        if self.tikz_enabled:
            self.tikz_items.append(TikzItem(picture, "tikzcd", m.file, m.line, fallback))
            out.blk(ph("T", len(self.tikz_items) - 1))
        else:
            self.warn(m.file, m.line, "environment tikzcd is not rendered; shown as source")
            out.blk(fallback)
        return True

    @staticmethod
    def _split_lines(toks: list[Token]) -> list[tuple[list[Token], list[Token]]]:
        """Split at top-level \\\\ (not inside braces or nested environments)."""
        lines: list[tuple[list[Token], list[Token]]] = []
        cur: list[Token] = []
        depth = 0
        i = 0
        while i < len(toks):
            t = toks[i]
            if t.kind == SPECIAL and t.value == "{":
                depth += 1
            elif t.kind == SPECIAL and t.value == "}":
                depth -= 1
            elif t.kind == CMD and t.value == "begin":
                depth += 1
            elif t.kind == CMD and t.value == "end":
                depth -= 1
            elif t.kind == CMD and t.value == "\\" and depth == 0:
                sep = [t]
                j = i + 1
                if j < len(toks) and toks[j].kind == TEXT and toks[j].value == "*":
                    sep.append(toks[j])
                    j += 1
                k = j
                while k < len(toks) and toks[k].kind == WS:
                    k += 1
                if k < len(toks) and toks[k].is_char("["):
                    e = next((q for q in range(k, len(toks)) if toks[q].is_char("]")), None)
                    if e is not None:
                        sep.extend(toks[j:e + 1])
                        j = e + 1
                lines.append((cur, sep))
                cur = []
                i = j
                continue
            cur.append(t)
            i += 1
        lines.append((cur, []))
        return lines

    @staticmethod
    def _line_info(toks: list[Token]):
        """Strip \\label, \\nonumber/\\notag, \\qedhere from one math line.
        Returns (tokens, [(label, token)], tag or None, notag, qedhere)."""
        out: list[Token] = []
        labels: list[tuple[str, Token]] = []
        tag = None
        notag = False
        qed = False
        toks = list(toks)
        i = 0
        while i < len(toks):
            t = toks[i]
            if t.kind == CMD and t.value == "label":
                arg, j = read_argument(toks, i + 1)
                labels.append((join(arg or []).strip(), t))
                i = j
                continue
            if t.kind == CMD and t.value in ("nonumber", "notag"):
                notag = True
                i += 1
                continue
            if t.kind == CMD and t.value == "qedhere":
                qed = True
                i += 1
                continue
            if t.kind == CMD and t.value == "tag":
                j = i + 1
                star = j < len(toks) and toks[j].kind == TEXT and toks[j].value.startswith("*")
                arg, j2 = read_argument(toks, j + 1 if star and toks[j].value == "*" else j)
                tag = join(arg or []).strip()
                out.extend(toks[i:j2])
                i = j2
                continue
            out.append(t)
            i += 1
        return out, labels, tag, notag, qed
