"""User macro table (\\newcommand & co.) and token-level expansion."""
from __future__ import annotations

from dataclasses import dataclass, field

from .tokenizer import CMD, PARAM, PAR, SPECIAL, TEXT, WS, Token, join, tokenize

MAX_DEPTH = 40
MAX_TOKENS = 200_000


# markers substituted for absent xparse arguments / star flags (evaluated by eval_conditionals)
NOVALUE = Token(CMD, "texgraph@NoValue", "-NoValue-", "<builtin>", 0)
BOOL_TRUE = Token(CMD, "BooleanTrue", "\\BooleanTrue", "<builtin>", 0)
BOOL_FALSE = Token(CMD, "BooleanFalse", "\\BooleanFalse", "<builtin>", 0)
CONDITIONALS = {"IfNoValueTF", "IfNoValueT", "IfNoValueF", "IfValueTF", "IfValueT", "IfValueF",
                "IfBooleanTF", "IfBooleanT", "IfBooleanF"}


@dataclass(frozen=True)
class Arg:
    """One xparse argument: m (mandatory), o (optional [..], default or -NoValue-), t (flag token,
    e.g. s = t*), d (delimited optional), r (delimited required), e (embellishment), g (optional {..})."""
    kind: str
    open: str = ""
    close: str = ""
    default: tuple[Token, ...] | None = None


@dataclass
class Macro:
    name: str
    nargs: int
    body: list[Token]
    default: list[Token] | None = None   # default for optional first argument
    spec: tuple[Arg, ...] | None = None  # xparse-style signature (overrides nargs/default)

    def as_mathjax(self) -> str | list | None:
        if self.spec is not None:
            return None
        src = "".join(t.src for t in self.body)
        if self.nargs == 0:
            return src
        if self.default is not None:
            return [src, self.nargs, "".join(t.src for t in self.default)]
        return [src, self.nargs]


@dataclass
class MacroTable:
    macros: dict[str, Macro] = field(default_factory=dict)
    warnings: list[dict] = field(default_factory=list)

    def define(self, m: Macro) -> None:
        self.macros[m.name] = m

    def __contains__(self, name: str) -> bool:
        return name in self.macros

    def mathjax_macros(self) -> dict:
        """Macros MathJax can define itself (letter names only); a backstop after expansion."""
        out = {}
        for n, m in self.macros.items():
            if n.isalpha() and (mj := m.as_mathjax()) is not None:
                out[n] = mj
        return out

    def client_macros(self) -> dict[str, list]:
        """{name: [body, nargs]} for MathJax in the browser: letter names, mandatory args only,
        bodies expanded against the other user macros."""
        out: dict[str, list] = {}
        for n, m in self.macros.items():
            if not n.isalpha() or m.spec is not None or m.default is not None:
                continue
            out[n] = [join(self.expand(m.body)).strip(), m.nargs]
        return out

    def expand(self, tokens: list[Token], depth: int = 0) -> list[Token]:
        """Expand every user macro in `tokens` (recursively, depth-capped)."""
        if not self.macros or not any(t.kind == CMD and t.value in self.macros for t in tokens):
            return tokens
        tokens = list(tokens)   # read_argument may split a text run in place
        out: list[Token] = []
        i, n = 0, len(tokens)
        while i < n:
            t = tokens[i]
            m = self.macros.get(t.value) if t.kind == CMD else None
            if m is None:
                out.append(t)
                i += 1
                continue
            if depth >= MAX_DEPTH or len(out) > MAX_TOKENS:
                self.warnings.append({"file": t.file, "line": t.line,
                                      "message": f"macro \\{m.name}: expansion depth cap reached"})
                out.extend(tokens[i:])
                break
            args, j = read_macro_args(tokens, i + 1, m)
            body = [b.at(t.file, t.line) for b in instantiate(m, args)]
            expanded = self.expand(body, depth + 1)
            if _needs_group(out, expanded):
                # \widehat\cO: TeX hands the macro to \widehat as ONE token; keep it one argument
                expanded = ([Token(SPECIAL, "{", "{", t.file, t.line)] + expanded
                            + [Token(SPECIAL, "}", "}", t.file, t.line)])
            out.extend(expanded)
            i = j
        return out


# math commands that take one argument: an unbraced macro after them must stay one argument
_ARG_CMDS = {"hat", "widehat", "tilde", "widetilde", "bar", "overline", "underline", "vec", "dot",
             "ddot", "dddot", "check", "breve", "acute", "grave", "mathring", "overrightarrow",
             "overleftarrow", "underbrace", "overbrace", "mathbb", "mathcal", "mathfrak", "mathrm",
             "mathbf", "mathsf", "mathit", "mathtt", "mathscr", "mathbfit", "boldsymbol", "bm",
             "pmb", "operatorname", "frac", "dfrac", "tfrac", "cfrac", "binom", "dbinom", "tbinom",
             "sqrt", "text", "mbox", "boxed", "cancel", "overset", "underset", "stackrel", "phantom",
             "hphantom", "vphantom", "mathop", "mathbin", "mathrel", "mathopen", "mathclose", "mathord",
             "widecheck", "utilde", "lim", "xrightarrow", "xleftarrow"}


def _needs_group(out: list[Token], body: list[Token]) -> bool:
    """A multi-token expansion used as an unbraced argument (x_\\cO, \\widehat\\cO)."""
    if not out:
        return False
    prev = out[-1]
    takes_arg = (prev.kind == SPECIAL and prev.value in "^_") or (prev.kind == CMD and prev.value in _ARG_CMDS)
    return takes_arg and sum(1 for b in body if b.kind not in (WS, PAR)) > 1


def read_macro_args(tokens: list[Token], j: int, m: Macro) -> tuple[list[list[Token]], int]:
    if m.spec is not None:
        return read_spec_args(tokens, j, m.spec)
    args: list[list[Token]] = []
    if m.default is not None:
        opt, j2 = read_optional(tokens, j)
        args.append(opt if opt is not None else m.default)
        j = j2
    while len(args) < m.nargs:
        arg, j = read_argument(tokens, j)
        args.append(arg if arg is not None else [])
    return args, j


def instantiate(m: Macro, args: list[list[Token]]) -> list[Token]:
    body = substitute(m.body, args)
    return eval_conditionals(body) if m.spec is not None else body


def parse_spec(tokens: list[Token]) -> tuple[Arg, ...]:
    """xparse argument specification (`m o O{x} s t+ d() D<>{x} r() e{^_} g`); unknown letters
    are read as mandatory arguments."""
    items: list = []
    k = 0
    while k < len(tokens):
        t = tokens[k]
        if t.kind == SPECIAL and t.value == "{":
            inner, k = read_group(tokens, k)
            items.append(tuple(inner))
            continue
        if t.kind == TEXT:
            items.extend(t.value)
        elif t.kind in (CMD, SPECIAL):
            items.append(t.src or t.value)
        k += 1
    out: list[Arg] = []
    it = iter(items)

    def nxt():
        return next(it, "")

    def chars(x) -> str:
        return x if isinstance(x, str) else "".join(tk.src for tk in x)

    for c in it:
        if not isinstance(c, str) or c in "+!":
            continue
        if c in ">=":
            nxt()
        elif c == "o":
            out.append(Arg("o"))
        elif c == "O":
            out.append(Arg("o", default=tuple(g) if isinstance(g := nxt(), tuple) else ()))
        elif c == "s":
            out.append(Arg("t", "*"))
        elif c == "t":
            out.append(Arg("t", chars(nxt())))
        elif c in "dD":
            a, b = chars(nxt()), chars(nxt())
            dflt = (tuple(g) if isinstance(g := nxt(), tuple) else ()) if c == "D" else None
            out.append(Arg("d", a, b, dflt))
        elif c in "rR":
            a, b = chars(nxt()), chars(nxt())
            if c == "R":
                nxt()
            out.append(Arg("r", a, b))
        elif c in "eE":
            g = nxt()
            if c == "E":
                nxt()
            for ch in chars(g):
                out.append(Arg("e", ch))
        elif c in "gG":
            if c == "G":
                nxt()
            out.append(Arg("g"))
        elif c.isalpha():
            out.append(Arg("m"))
    return tuple(out)


def _consume(tokens: list[Token], i: int, ch: str) -> int | None:
    """If the next token (after spaces) starts with `ch`, consume that prefix and return the index
    where the rest continues (a text run is shortened in place, so the list length never changes)."""
    j = skip_ws(tokens, i)
    if j >= len(tokens) or not ch:
        return None
    t = tokens[j]
    if t.src == ch or (t.kind == SPECIAL and t.value == ch):
        return j + 1
    if t.kind == TEXT and t.value.startswith(ch):
        rest = t.value[len(ch):]
        if not rest:
            return j + 1
        tokens[j] = Token(TEXT, rest, rest, t.file, t.line)
        return j
    return None


def _read_delimited(tokens: list[Token], k: int, close: str) -> tuple[list[Token], int]:
    """Read from tokens[k] up to `close` at brace depth 0 (the opener is already consumed)."""
    out: list[Token] = []
    depth = 0
    while k < len(tokens):
        t = tokens[k]
        if t.kind == SPECIAL and t.value == "{":
            depth += 1
        elif t.kind == SPECIAL and t.value == "}":
            depth -= 1
        elif depth == 0 and (t.src == close or (t.kind == TEXT and close in t.value)):
            if t.kind == TEXT and t.value != close:
                before, after = t.value.split(close, 1)
                if before:
                    out.append(Token(TEXT, before, before, t.file, t.line))
                if after:
                    tokens[k] = Token(TEXT, after, after, t.file, t.line)
                    return out, k
            return out, k + 1
        out.append(t)
        k += 1
    return out, k


def read_spec_args(tokens: list[Token], j: int, spec: tuple[Arg, ...]) -> tuple[list[list[Token]], int]:
    args: list[list[Token]] = []
    for a in spec:
        if a.kind == "m":
            arg, j = read_argument(tokens, j)
            args.append(arg if arg is not None else [])
        elif a.kind == "o":
            opt, j = read_optional(tokens, j)
            args.append(opt if opt is not None else (list(a.default) if a.default is not None else [NOVALUE]))
        elif a.kind == "t":
            k = _consume(tokens, j, a.open)
            args.append([BOOL_FALSE] if k is None else [BOOL_TRUE])
            j = j if k is None else k
        elif a.kind in ("d", "r"):
            k = _consume(tokens, j, a.open)
            if k is None:
                args.append(list(a.default) if a.default is not None else [NOVALUE])
            else:
                arg, j = _read_delimited(tokens, k, a.close)
                args.append(arg)
        elif a.kind == "e":
            k = _consume(tokens, j, a.open)
            if k is None:
                args.append([NOVALUE])
            else:
                arg, j = read_argument(tokens, k)
                args.append(arg or [])
        elif a.kind == "g":
            k = skip_ws(tokens, j)
            if k < len(tokens) and tokens[k].kind == SPECIAL and tokens[k].value == "{":
                arg, j = read_group(tokens, k)
                args.append(arg)
            else:
                args.append([NOVALUE])
    return args, j


def _strip(tokens: list[Token]) -> list[Token]:
    return [t for t in tokens if t.kind not in (WS, PAR)]


def eval_conditionals(tokens: list[Token]) -> list[Token]:
    """Evaluate \\IfNoValueTF / \\IfValueTF / \\IfBooleanTF (and their T / F forms)."""
    if not any(t.kind == CMD and t.value in CONDITIONALS for t in tokens):
        return tokens
    tokens = list(tokens)
    out: list[Token] = []
    i = 0
    while i < len(tokens):
        t = tokens[i]
        if not (t.kind == CMD and t.value in CONDITIONALS):
            out.append(t)
            i += 1
            continue
        name = t.value
        test, j = read_argument(tokens, i + 1)
        branches = []
        for _ in range(2 if name.endswith("TF") else 1):
            b, j = read_argument(tokens, j)
            branches.append(b or [])
        val = _strip(test or [])
        if name.startswith("IfBoolean"):
            truth = len(val) == 1 and val[0].kind == CMD and val[0].value == "BooleanTrue"
        else:
            truth = len(val) == 1 and val[0].kind == CMD and val[0].value == NOVALUE.value
            if name.startswith("IfValue"):
                truth = not truth
        if name.endswith("TF"):
            chosen = branches[0] if truth else branches[1]
        elif name.endswith("T"):
            chosen = branches[0] if truth else []
        else:
            chosen = [] if truth else branches[0]
        out.extend(eval_conditionals(chosen))
        i = j
    return out


def substitute(body: list[Token], args: list[list[Token]]) -> list[Token]:
    out: list[Token] = []
    for b in body:
        if b.kind == PARAM:
            if b.value == "#":
                out.append(Token(SPECIAL, "#", "#", b.file, b.line))
            else:
                k = int(b.value) - 1
                if 0 <= k < len(args):
                    out.extend(args[k])
        else:
            out.append(b)
    return out


def skip_ws(tokens: list[Token], i: int, allow_par: bool = False) -> int:
    while i < len(tokens) and (tokens[i].kind == WS or (allow_par and tokens[i].kind == PAR)):
        i += 1
    return i


def read_group(tokens: list[Token], i: int) -> tuple[list[Token], int]:
    """tokens[i] is '{'; return (inner tokens, index after matching '}')."""
    depth = 0
    j = i
    while j < len(tokens):
        t = tokens[j]
        if t.kind == SPECIAL and t.value == "{":
            depth += 1
        elif t.kind == SPECIAL and t.value == "}":
            depth -= 1
            if depth == 0:
                return tokens[i + 1:j], j + 1
        j += 1
    return tokens[i + 1:], len(tokens)


def read_argument(tokens: list[Token], i: int) -> tuple[list[Token] | None, int]:
    """A mandatory TeX argument: a braced group, or one token (first char of a text run)."""
    i = skip_ws(tokens, i)
    if i >= len(tokens):
        return None, i
    t = tokens[i]
    if t.kind == SPECIAL and t.value == "{":
        return read_group(tokens, i)
    if t.kind == TEXT and len(t.value) > 1:
        head = Token(TEXT, t.value[0], t.value[0], t.file, t.line)
        rest = Token(TEXT, t.value[1:], t.value[1:], t.file, t.line)
        tokens[i] = rest   # split the run in place: the remainder stays in the stream
        return [head], i
    return [t], i + 1


def read_optional(tokens: list[Token], i: int) -> tuple[list[Token] | None, int]:
    j = skip_ws(tokens, i)
    if j >= len(tokens) or not tokens[j].is_char("["):
        return None, i
    depth = 0
    k = j
    while k < len(tokens):
        t = tokens[k]
        if t.kind == SPECIAL and t.value == "{":
            depth += 1
        elif t.kind == SPECIAL and t.value == "}":
            depth -= 1
        elif t.is_char("]") and depth == 0:
            return tokens[j + 1:k], k + 1
        k += 1
    return None, i


def macro_from_tex(name: str, body: str, nargs: int = 0) -> Macro:
    return Macro(name, nargs, tokenize(body, "<builtin>"))
