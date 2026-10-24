"""Declarations scanned from the whole token stream: theorem environments (amsthm, ntheorem,
thmtools), user macros, tcolorbox callouts, \\newenvironment, cleveref options, title."""
from __future__ import annotations

from dataclasses import dataclass, field

from .macros import Macro, MacroTable, parse_spec, read_argument, read_group, read_optional, skip_ws
from .tokenizer import CMD, PARAM, SPECIAL, TEXT, WS, Token, join, tokenize

# reference commands understood natively (texgraph.toml ref_commands adds more)
REF_CMDS = {"ref", "cref", "Cref", "eqref", "autoref", "Autoref", "pageref", "nameref",
            "cpageref", "Cpageref", "labelcref", "crefrange", "Crefrange", "hyperref",
            "vref", "Vref", "Nameref", "namecref", "nameCref", "lcnamecref", "namecrefs",
            "nameCrefs", "lcnamecrefs"}
# bodies that read ahead with \@ifnextchar / \@ifstar cannot be expanded token-wise: such macros
# are left undefined, so their uses render as unknown commands
_LOOKAHEAD = {"@ifnextchar", "@ifstar", "kernel@ifnextchar", "@ifnextchar[", "new@ifnextchar"}
# commands the walker implements itself: a book's redefinition (usually layout code built on
# \@startsection & co.) is ignored, otherwise every heading would render as LaTeX internals
PROTECTED = {"part", "chapter", "section", "subsection", "subsubsection", "paragraph", "subparagraph",
             "label", "caption", "footnote", "item", "maketitle", "appendix", "begin", "end", "cite",
             "includegraphics", "url", "href", "qedhere", "bibliography", "tableofcontents", "thanks",
             "title", "author", "date", "emph", "textbf", "textit", "frontmatter", "mainmatter",
             "backmatter", "today"} | REF_CMDS
_DOC_CMDS = {"NewDocumentCommand", "RenewDocumentCommand", "ProvideDocumentCommand",
             "DeclareDocumentCommand", "NewExpandableDocumentCommand",
             "RenewExpandableDocumentCommand", "ProvideExpandableDocumentCommand",
             "DeclareExpandableDocumentCommand"}
_DOC_ENVS = {"NewDocumentEnvironment", "RenewDocumentEnvironment", "ProvideDocumentEnvironment",
             "DeclareDocumentEnvironment"}
_TIKZ_SETUP = {"usetikzlibrary", "tikzset", "pgfplotsset", "tikzstyle", "usepgfplotslibrary",
               "tikzcdset"}

ABBREV = {"definition": "Def", "theorem": "Thm", "proposition": "Prop", "lemma": "Lem",
          "corollary": "Cor", "example": "Ex", "exercise": "Exr", "conjecture": "Conj",
          "claim": "Claim", "notation": "Not", "problem": "Prob", "assumption": "Asm",
          "axiom": "Ax", "hypothesis": "Hyp", "fact": "Fact", "observation": "Obs",
          "question": "Q", "construction": "Constr", "algorithm": "Alg", "property": "Prop"}


@dataclass
class TheoremType:
    env: str
    display: str
    counter: str | None        # None = unnumbered
    style: str                 # plain | definition | remark | ...
    parent: str | None = None  # numberwithin for an own counter
    abbrev_override: str | None = None
    tcb_prefix: str | None = None   # \newtcbtheorem: usage is \begin{env}{title}{label}, label = prefix:label

    @property
    def numbered(self) -> bool:
        return self.counter is not None

    @property
    def is_node(self) -> bool:
        return self.numbered and self.style != "remark"

    @property
    def abbrev(self) -> str:
        if self.abbrev_override:
            return self.abbrev_override
        key = self.display.lower()
        return ABBREV.get(key) or ABBREV.get(self.env.lower()) or (
            self.display if len(self.display) <= 5 else self.display[:3])


@dataclass
class Callout:
    name: str
    title: list[Token] | None   # value of title= in the tcolorbox options, or None
    nargs: int = 0
    has_optional: bool = False


@dataclass
class UserEnv:
    name: str
    nargs: int
    has_optional: bool


@dataclass
class Declarations:
    doc_class: str = "book"
    theorems: dict[str, TheoremType] = field(default_factory=dict)
    own_counters: dict[str, str | None] = field(default_factory=dict)   # counter -> parent
    macros: MacroTable = field(default_factory=MacroTable)
    callouts: dict[str, Callout] = field(default_factory=dict)
    user_envs: dict[str, UserEnv] = field(default_factory=dict)
    numberwithin: list[tuple[str, str]] = field(default_factory=list)
    cref_capitalise: bool = False
    cref_noabbrev: bool = False
    cleveref_loaded: bool = False
    crefnames: dict[str, tuple[str, str]] = field(default_factory=dict)   # type -> (sing, plural)
    Crefnames: dict[str, tuple[str, str]] = field(default_factory=dict)
    title: list[Token] | None = None
    authors: list[list[Token]] = field(default_factory=list)
    affils: list[list[Token]] = field(default_factory=list)   # \affil, \affiliation, \institute, \address
    date: list[Token] | None = None
    graphicspath: list[str] = field(default_factory=list)
    class_options: list[str] = field(default_factory=list)
    packages: list[str] = field(default_factory=list)
    ref_cmds: set[str] = field(default_factory=lambda: set(REF_CMDS))
    config_ref_cmds: set[str] = field(default_factory=set)
    ignore_envs: set[str] = field(default_factory=set)
    counter_ops: list[tuple[str, str, int]] = field(default_factory=list)   # preamble (op, counter, n)
    counter_nostar: set[str] = field(default_factory=set)    # \counterwithin*: reset only, no prefix
    tikz_setup: list[str] = field(default_factory=list)      # \usetikzlibrary & co. as source
    bib_files: list[str] = field(default_factory=list)
    external_docs: list[tuple[str, str]] = field(default_factory=list)   # xr: (label prefix, document)
    beamer_numbered: bool = False
    has_document: bool = False
    warnings: list[dict] = field(default_factory=list)

    @property
    def author(self) -> list[Token] | None:
        return self.authors[0] if self.authors else None


def _text_of(tokens: list[Token] | None) -> str:
    return join(tokens or []).strip()


def _star(tokens: list[Token], i: int) -> tuple[bool, int]:
    j = skip_ws(tokens, i)
    if j < len(tokens) and tokens[j].kind == TEXT and tokens[j].value.startswith("*"):
        t = tokens[j]
        if len(t.value) == 1:
            return True, j + 1
        rest = t.value[1:]
        tokens[j] = Token(TEXT, rest, rest, t.file, t.line)
        return True, j
    return False, i


def _cs_name(tokens: list[Token], i: int) -> tuple[str | None, int]:
    """Read the macro name being defined: {\\foo} or \\foo."""
    j = skip_ws(tokens, i)
    if j >= len(tokens):
        return None, j
    if tokens[j].is_char("{"):
        inner, k = read_group(tokens, j)
        inner = [t for t in inner if t.kind != WS]
        if inner and inner[0].kind == CMD:
            return inner[0].value, k
        return None, k
    if tokens[j].kind == CMD:
        return tokens[j].value, j + 1
    return None, j


def _with_suffix(d: Declarations, tokens: list[Token], j: int) -> int:
    """suffix package: `\\WithSuffix\\newcommand\\thmref*[1]{body}` defines the starred variant of an
    existing macro. The macro becomes `s`-flagged: `\\IfBooleanTF{#1}{starred body}{plain body}`, with
    the parameters of both bodies shifted by one. Other suffixes and shapes: the definition is skipped
    (never read as a redefinition of the base macro). Returns the index after the definition."""
    k = skip_ws(tokens, j)
    if k >= len(tokens) or tokens[k].kind != CMD or tokens[k].value not in (
            "newcommand", "renewcommand", "providecommand", "DeclareRobustCommand"):
        return j
    cs, k = _cs_name(tokens, k + 1)
    star, k = _star(tokens, k)
    nargs_t, k = read_optional(tokens, k)
    default, k = read_optional(tokens, k)
    body, k = read_argument(tokens, k)
    base = d.macros.macros.get(cs) if cs else None
    nargs = int(_text_of(nargs_t)) if _text_of(nargs_t).isdigit() else 0
    if not star or body is None or base is None or base.spec is not None or base.default is not None \
            or default is not None or nargs != base.nargs:
        return k
    from .macros import Arg

    def shift(toks: list[Token]) -> list[Token]:
        return [Token(PARAM, str(int(t.value) + 1), f"#{int(t.value) + 1}", t.file, t.line)
                if t.kind == PARAM and t.value.isdigit() else t for t in toks]

    def grp(toks: list[Token], at: Token) -> list[Token]:
        return [Token(SPECIAL, "{", "{", at.file, at.line), *toks, Token(SPECIAL, "}", "}", at.file, at.line)]

    t0 = tokens[j]
    flag = Token(PARAM, "1", "#1", t0.file, t0.line)
    combined = ([Token(CMD, "IfBooleanTF", "\\IfBooleanTF", t0.file, t0.line)] + grp([flag], t0)
                + grp(shift(body), t0) + grp(shift(base.body), t0))
    d.macros.define(Macro(cs, nargs + 1, combined, None, (Arg("t", "*"),) + (Arg("m"),) * nargs))
    return k


def _keyvals(tokens: list[Token]) -> dict[str, list[Token]]:
    """Split `key=value, key2={v}` at depth-0 commas."""
    out: dict[str, list[Token]] = {}
    parts: list[list[Token]] = [[]]
    depth = 0
    for t in tokens:
        if t.is_char("{"):
            depth += 1
        elif t.is_char("}"):
            depth -= 1
        if depth == 0 and t.kind == TEXT and "," in t.value:
            pieces = t.value.split(",")
            for k, piece in enumerate(pieces):
                if piece:
                    parts[-1].append(Token(TEXT, piece, piece, t.file, t.line))
                if k < len(pieces) - 1:
                    parts.append([])
            continue
        parts[-1].append(t)
    for part in parts:
        src_key: list[str] = []
        val: list[Token] | None = None
        for idx, t in enumerate(part):
            if val is None and t.kind == TEXT and "=" in t.value:
                before, after = t.value.split("=", 1)
                src_key.append(before)
                val = ([Token(TEXT, after, after, t.file, t.line)] if after else []) + part[idx + 1:]
                break
            src_key.append(t.src)
        key = "".join(src_key).strip()
        if not key:
            continue
        if val is None:
            out[key] = []
            continue
        while val and val[0].kind == WS:
            val = val[1:]
        while val and val[-1].kind == WS:
            val = val[:-1]
        if val and val[0].is_char("{"):
            inner, end = read_group(val, 0)
            if end >= len(val):
                val = inner
        out[key] = val
    return out


def _uses_lookahead(body: list[Token] | None) -> bool:
    toks = body or []
    for k, t in enumerate(toks):
        if t.kind == CMD and t.value in _LOOKAHEAD:
            return True
        if (t.kind == CMD and t.value == "@" and k + 1 < len(toks) and toks[k + 1].kind == TEXT
                and toks[k + 1].value.startswith(("ifnextchar", "ifstar"))):
            return True
    return False


def _paired_delimiter(cs: str, left: list[Token], right: list[Token], body: list[Token] | None,
                      nargs: int, file: str, line: int) -> Macro:
    """mathtools \\DeclarePairedDelimiter(X): \\cs{x}, \\cs*{x} (\\left..\\right), \\cs[\\big]{x}."""
    lsrc, rsrc = join(left).strip(), join(right).strip()
    tpl = (f"\\IfBooleanTF{{#1}}{{\\left{lsrc} \\texgraphBODY\\right{rsrc} }}"
           f"{{\\IfNoValueTF{{#2}}{{{lsrc} \\texgraphBODY{rsrc} }}"
           f"{{\\mathopen{{#2{lsrc} }}\\texgraphBODY\\mathclose{{#2{rsrc} }}}}}}")
    if body is None:
        inner = [Token(PARAM, "3", "#3", file, line)]
    else:   # X form: the user's #k becomes #(k+2); \delimsize has no MathJax meaning here
        inner = [Token(PARAM, str(int(b.value) + 2), f"#{int(b.value) + 2}", b.file, b.line)
                 if b.kind == PARAM and b.value.isdigit() else b
                 for b in body if not (b.kind == CMD and b.value == "delimsize")]
    toks: list[Token] = []
    for tk in tokenize(tpl, file, line):
        toks.extend(inner if tk.kind == CMD and tk.value == "texgraphBODY" else [tk])
    from .macros import Arg
    spec = (Arg("t", "*"), Arg("o")) + (Arg("m"),) * max(nargs, 0)
    return Macro(cs, len(spec), toks, None, spec)


def scan(tokens: list[Token]) -> Declarations:
    d = Declarations()
    style = "plain"
    tokens = list(tokens)
    in_document = False
    i, n = 0, len(tokens)
    while i < n:
        t = tokens[i]
        if t.kind != CMD:
            i += 1
            continue
        name = t.value
        j = i + 1
        try:
            if name == "begin" and not in_document:
                arg, j = read_argument(tokens, j)
                if _text_of(arg) == "document":
                    in_document = d.has_document = True
                else:
                    j = i + 1
            elif name == "documentclass":
                opt, j = read_optional(tokens, j)
                arg, j = read_argument(tokens, j)
                d.doc_class = _text_of(arg)
                d.class_options = [o.strip() for o in _text_of(opt).split(",") if o.strip()]
            elif name == "usepackage":
                opt, j = read_optional(tokens, j)
                arg, j = read_argument(tokens, j)
                pkgs = [p.strip() for p in _text_of(arg).split(",")]
                d.packages.extend(p for p in pkgs if p)
                if "cleveref" in pkgs:
                    d.cleveref_loaded = True
                    opts = {o.strip() for o in _text_of(opt).split(",")}
                    d.cref_capitalise = bool(opts & {"capitalise", "capitalize"})
                    d.cref_noabbrev = "noabbrev" in opts
            elif name == "theoremstyle":
                arg, j = read_argument(tokens, j)
                style = _text_of(arg)
            elif name in ("newtheorem", "newmdtheoremenv"):
                star, j = _star(tokens, j)
                star = star or style.startswith("nonumber")   # ntheorem nonumberplain/-break
                if name == "newmdtheoremenv":
                    _, j = read_optional(tokens, j)   # mdframed options
                env, j = read_argument(tokens, j)
                shared, j = read_optional(tokens, j)
                display, j = read_argument(tokens, j)
                parent, j = read_optional(tokens, j)
                env_name = _text_of(env)
                if star:
                    counter = None
                elif shared is not None:
                    counter = _text_of(shared)
                else:
                    counter = env_name
                    d.own_counters[env_name] = _text_of(parent) or None
                d.theorems[env_name] = TheoremType(env_name, _text_of(display), counter, style,
                                                   _text_of(parent) or None)
            elif name == "declaretheorem":
                opt, j = read_optional(tokens, j)
                env, j = read_argument(tokens, j)
                env_name = _text_of(env)
                kv = _keyvals(opt or [])
                display = _text_of(kv.get("name") or kv.get("title")) or env_name.capitalize()
                thm_style = _text_of(kv.get("style")) or style
                if _text_of(kv.get("numbered")) == "no":
                    counter = None
                elif "sibling" in kv or "sharenumber" in kv:
                    counter = _text_of(kv.get("sibling") or kv.get("sharenumber"))
                else:
                    counter = env_name
                    d.own_counters[env_name] = _text_of(kv.get("numberwithin") or kv.get("parent")) or None
                d.theorems[env_name] = TheoremType(env_name, display, counter, thm_style,
                                                   d.own_counters.get(env_name))
            elif name == "spnewtheorem":   # Springer classes: {env}[shared]{Caption}[within]{font}{font}
                star, j = _star(tokens, j)
                env, j = read_argument(tokens, j)
                shared, j = read_optional(tokens, j)
                display, j = read_argument(tokens, j)
                parent, j = read_optional(tokens, j)
                _, j = read_argument(tokens, j)
                _, j = read_argument(tokens, j)
                env_name = _text_of(env)
                if env_name != "proof":
                    if star:
                        counter = None
                    elif shared is not None:
                        counter = _text_of(shared)
                    else:
                        counter = env_name
                        d.own_counters[env_name] = _text_of(parent) or None
                    d.theorems[env_name] = TheoremType(env_name, _text_of(display), counter, style,
                                                       _text_of(parent) or None)
            elif name in ("newtcbtheorem", "renewtcbtheorem"):
                init, j = read_optional(tokens, j)
                env, j = read_argument(tokens, j)
                display, j = read_argument(tokens, j)
                _, j = read_argument(tokens, j)
                prefix, j = read_argument(tokens, j)
                env_name = _text_of(env)
                kv = _keyvals(init or [])
                parent = _text_of(kv.get("number within")) or None
                if "no counter" in kv or "unnumbered" in kv:
                    counter = None
                elif kv.get("use counter from"):
                    other = _text_of(kv["use counter from"])
                    counter = d.theorems[other].counter if other in d.theorems else other
                elif kv.get("use counter") or kv.get("use counter*"):
                    counter = _text_of(kv.get("use counter") or kv.get("use counter*"))
                else:
                    counter = env_name
                    d.own_counters[env_name] = parent
                pre = _text_of(prefix)
                d.theorems[env_name] = TheoremType(env_name, _text_of(display), counter, style, parent,
                                                   tcb_prefix=pre)
                d.theorems[env_name + "*"] = TheoremType(env_name + "*", _text_of(display), None, style,
                                                         tcb_prefix=pre)
            elif name in _DOC_CMDS:
                cs, j = _cs_name(tokens, j)
                spec_t, j = read_argument(tokens, j)
                body, j = read_argument(tokens, j)
                if cs is not None and not (name.startswith("Provide") and cs in d.macros):
                    spec = parse_spec(spec_t or [])
                    d.macros.define(Macro(cs, len(spec), body or [], None, spec))
            elif name in _DOC_ENVS:
                env, j = read_argument(tokens, j)
                spec_t, j = read_argument(tokens, j)
                _, j = read_argument(tokens, j)
                _, j = read_argument(tokens, j)
                spec = parse_spec(spec_t or [])
                has_opt = bool(spec) and spec[0].kind == "o"
                d.user_envs[_text_of(env)] = UserEnv(_text_of(env), len(spec), has_opt)
            elif name in ("DeclarePairedDelimiter", "DeclarePairedDelimiterX"):
                cs, j = _cs_name(tokens, j)
                nargs_t, j = read_optional(tokens, j)
                left, j = read_argument(tokens, j)
                right, j = read_argument(tokens, j)
                body = None
                if name.endswith("X"):
                    body, j = read_argument(tokens, j)
                nargs = int(_text_of(nargs_t)) if _text_of(nargs_t).isdigit() else 1
                if cs is not None:
                    d.macros.define(_paired_delimiter(cs, left or [], right or [], body,
                                                      nargs if body is not None else 1, t.file, t.line))
            elif name == "WithSuffix":
                j = _with_suffix(d, tokens, j)
            elif name in ("newcommand", "renewcommand", "providecommand", "DeclareRobustCommand"):
                _, j = _star(tokens, j)
                cs, j = _cs_name(tokens, j)
                nargs_t, j = read_optional(tokens, j)
                default, j = read_optional(tokens, j)
                body, j = read_argument(tokens, j)
                if cs is not None and (_uses_lookahead(body) or cs in PROTECTED):
                    if cs not in PROTECTED:
                        d.macros.macros.pop(cs, None)
                elif cs is not None:
                    nargs = int(_text_of(nargs_t) or 0) if _text_of(nargs_t).isdigit() else 0
                    if not (name == "providecommand" and cs in d.macros):
                        d.macros.define(Macro(cs, nargs, body or [], default))
            elif name == "def" or name == "gdef":
                cs, j = _cs_name(tokens, j)
                nargs = 0
                while j < n and not tokens[j].is_char("{"):
                    if tokens[j].kind == PARAM:
                        nargs += 1
                    j += 1
                body, j = read_group(tokens, j) if j < n else ([], j)
                if cs is not None and cs not in PROTECTED:
                    d.macros.define(Macro(cs, nargs, body))
            elif name == "let":
                cs, j = _cs_name(tokens, j)
                j = skip_ws(tokens, j)
                if j < n and tokens[j].kind == TEXT and tokens[j].value.startswith("="):
                    j = skip_ws(tokens, j + 1)
                if cs is not None and j < n:
                    target = tokens[j]
                    j += 1
                    if target.kind == CMD and target.value in d.macros:
                        m = d.macros.macros[target.value]
                        d.macros.define(Macro(cs, m.nargs, m.body, m.default))
                    elif target.kind == CMD and target.value != cs:
                        d.macros.define(Macro(cs, 0, [target]))
            elif name == "DeclareMathOperator":
                star, j = _star(tokens, j)
                cs, j = _cs_name(tokens, j)
                body, j = read_argument(tokens, j)
                if cs is not None:
                    op = "operatorname*" if star else "operatorname"
                    tok = Token(CMD, op, "\\" + op, t.file, t.line)
                    d.macros.define(Macro(cs, 0, [tok, Token(SPECIAL, "{", "{", t.file, t.line),
                                                   *(body or []), Token(SPECIAL, "}", "}", t.file, t.line)]))
            elif name in ("newtcolorbox", "renewtcolorbox", "DeclareTColorBox"):
                _, j = read_optional(tokens, j)   # init options (rare)
                env, j = read_argument(tokens, j)
                nargs_t, j = read_optional(tokens, j)
                default, j = read_optional(tokens, j)
                opts, j = read_argument(tokens, j)
                nargs = int(_text_of(nargs_t)) if _text_of(nargs_t).isdigit() else 0
                kv = _keyvals(opts or [])
                d.callouts[_text_of(env)] = Callout(_text_of(env), kv.get("title"), nargs,
                                                    default is not None)
            elif name in ("newenvironment", "renewenvironment"):
                _, j = _star(tokens, j)
                env, j = read_argument(tokens, j)
                nargs_t, j = read_optional(tokens, j)
                default, j = read_optional(tokens, j)
                _, j = read_argument(tokens, j)
                _, j = read_argument(tokens, j)
                nargs = int(_text_of(nargs_t)) if _text_of(nargs_t).isdigit() else 0
                d.user_envs[_text_of(env)] = UserEnv(_text_of(env), nargs, default is not None)
            elif name in ("numberwithin", "counterwithin", "counterwithout"):
                star, j = _star(tokens, j)
                a, j = read_argument(tokens, j)
                b, j = read_argument(tokens, j)
                if name == "counterwithout":
                    d.numberwithin.append((_text_of(a), None))
                    d.counter_nostar.discard(_text_of(a))
                else:
                    d.numberwithin.append((_text_of(a), _text_of(b)))
                    if star and name == "counterwithin":
                        d.counter_nostar.add(_text_of(a))
            elif name in ("setcounter", "addtocounter") and not in_document:
                a, j = read_argument(tokens, j)
                b, j = read_argument(tokens, j)
                val = _text_of(b)
                if val.lstrip("-").isdigit():
                    d.counter_ops.append(("set" if name == "setcounter" else "add", _text_of(a), int(val)))
            elif name in _TIKZ_SETUP:
                start = i
                if name == "tikzstyle":   # \tikzstyle{name}=[options]
                    _, j = read_argument(tokens, j)
                    k = skip_ws(tokens, j)
                    if k < n and tokens[k].kind == TEXT and tokens[k].value.strip() == "=":
                        j = k + 1
                    _, j = read_optional(tokens, j)
                else:
                    _, j = read_optional(tokens, j)
                    _, j = read_argument(tokens, j)
                d.tikz_setup.append(join(tokens[start:j]).strip())
            elif name in ("bibliography", "addbibresource", "addglobalbib"):
                _, j = read_optional(tokens, j)
                arg, j = read_argument(tokens, j)
                d.bib_files.extend(p.strip() for p in _text_of(arg).split(",") if p.strip())
            elif name == "setbeamertemplate":
                arg, j = read_argument(tokens, j)
                opt, j = read_optional(tokens, j)
                if _text_of(arg) == "theorems" and _text_of(opt) in ("numbered", "ams style"):
                    d.beamer_numbered = True
            elif name in ("crefname", "Crefname"):
                typ, j = read_argument(tokens, j)
                sing, j = read_argument(tokens, j)
                plur, j = read_argument(tokens, j)
                target = d.crefnames if name == "crefname" else d.Crefnames
                target[_text_of(typ)] = (_text_of(sing), _text_of(plur))
            elif name == "title":
                _, j = read_optional(tokens, j)
                d.title, j = read_argument(tokens, j)
            elif name == "author":
                _, j = read_optional(tokens, j)
                arg, j = read_argument(tokens, j)
                d.authors.append(arg or [])
            elif name in ("affil", "affiliation", "institute", "address"):
                _, j = read_optional(tokens, j)
                arg, j = read_argument(tokens, j)
                d.affils.append(arg or [])
            elif name == "date":
                d.date, j = read_argument(tokens, j)
            elif name in ("externaldocument", "externalcitedocument"):
                opt, j = read_optional(tokens, j)
                arg, j = read_argument(tokens, j)
                if name == "externaldocument" and _text_of(arg):
                    d.external_docs.append((_text_of(opt), _text_of(arg)))
            elif name == "graphicspath":
                arg, j = read_argument(tokens, j)
                d.graphicspath = [p.strip("{} ") for p in _text_of(arg).split("}") if p.strip("{} ")]
            else:
                i += 1
                continue
        except (IndexError, ValueError) as exc:
            d.warnings.append({"file": t.file, "line": t.line,
                               "message": f"could not parse \\{name} declaration: {exc}"})
            j = i + 1
        i = max(j, i + 1)
    _package_macros(d)
    return d


# math macros of packages MathJax lacks (defined only when the package is loaded and the book does
# not define the name itself)
_PACKAGE_MACROS = {"nicefrac": ("nicefrac", r"{}^{#1}\!/\!{}_{#2}", 2),
                   "units": ("nicefrac", r"{}^{#1}\!/\!{}_{#2}", 2),
                   "xfrac": ("sfrac", r"{}^{#1}\!/\!{}_{#2}", 2),
                   "vogtwidebar": ("widebar", r"\overline{#1}", 1),
                   "mathabx": ("widebar", r"\overline{#1}", 1)}


def _package_macros(d: Declarations) -> None:
    from .macros import macro_from_tex
    for pkg in d.packages:
        if pkg in _PACKAGE_MACROS:
            name, body, nargs = _PACKAGE_MACROS[pkg]
            if name not in d.macros:
                d.macros.define(macro_from_tex(name, body, nargs))
