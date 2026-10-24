"""Token stream -> shallow document tree: Group / Env / Math nodes over plain tokens.

Commands stay as tokens; their arguments are read by the renderer from the following
siblings, the way TeX does it. Malformed input never raises: stray closers are dropped and
unclosed containers are closed at the end, each with a warning.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from .tokenizer import CMD, PAR, PARAM, SPECIAL, TEXT, WS, Token

MATH_ENVS = {
    "equation", "equation*", "align", "align*", "alignat", "alignat*", "gather", "gather*",
    "multline", "multline*", "flalign", "flalign*", "eqnarray", "eqnarray*", "displaymath", "math",
}


@dataclass
class Group:
    children: list
    toks: list[Token]          # including braces

    @property
    def line(self) -> int:
        return self.toks[0].line if self.toks else 0

    @property
    def file(self) -> str:
        return self.toks[0].file if self.toks else ""


@dataclass
class Env:
    name: str
    children: list
    toks: list[Token]          # \begin{..} .. \end{..}
    body: list[Token]          # tokens between the header and \end
    file: str
    line: int


@dataclass
class Math:
    display: bool
    env: str | None            # math environment name, None for $ / \( / \[ / $$
    tokens: list[Token]        # body
    toks: list[Token]          # including delimiters
    file: str
    line: int


Node = Token | Group | Env | Math


def node_tokens(nd: Node) -> list[Token]:
    return [nd] if isinstance(nd, Token) else nd.toks


def node_line(nd: Node) -> tuple[str, int]:
    if isinstance(nd, Token):
        return nd.file, nd.line
    if isinstance(nd, Group):
        return nd.file, nd.line
    return nd.file, nd.line


def _env_name(tokens: list[Token], i: int) -> tuple[str | None, int]:
    """tokens[i] is \\begin or \\end; read {name}. Returns (name, index after '}')."""
    j = i + 1
    while j < len(tokens) and tokens[j].kind == WS:
        j += 1
    if j >= len(tokens) or not tokens[j].is_char("{"):
        return None, i + 1
    k = j + 1
    parts = []
    while k < len(tokens) and not tokens[k].is_char("}"):
        if tokens[k].kind not in (TEXT, WS):
            return None, i + 1
        parts.append(tokens[k].value)
        k += 1
    return "".join(parts).strip(), k + 1


@dataclass
class _Frame:
    kind: str                  # root | group | env
    start: int                 # index of the opening token
    body_start: int
    name: str = ""
    children: list = field(default_factory=list)
    unmatched: bool = False    # \begin with no matching \end anywhere after it


SECTIONING = {"part", "chapter", "section", "subsection"}
# definitions whose brace-group bodies are code, not document structure: a \begin{figure} in the
# begin-code of \newenvironment and its \end{figure} in the end-code must not pair up as an Env
_DEFINERS = {"newcommand": 1, "renewcommand": 1, "providecommand": 1, "DeclareRobustCommand": 1,
             "newenvironment": 3, "renewenvironment": 3, "provideenvironment": 3,
             "NewDocumentCommand": 2, "RenewDocumentCommand": 2, "ProvideDocumentCommand": 2,
             "DeclareDocumentCommand": 2, "NewDocumentEnvironment": 4, "RenewDocumentEnvironment": 4,
             "DeclareDocumentEnvironment": 4, "def": 1, "gdef": 1, "edef": 1, "xdef": 1}


def _definition_end(tokens: list[Token], i: int) -> int:
    r"""tokens[i] is a definer: index after its last body group (i + 1 if the shape is not recognised).
    Groups to read after the command name: _DEFINERS[name]; a braced name counts as one more
    for the \newcommand / \NewDocumentCommand families (environment names are always braced)."""
    name = tokens[i].value
    want = _DEFINERS[name]
    k, n = i + 1, len(tokens)
    while k < n and (tokens[k].kind == WS or (tokens[k].kind == TEXT and tokens[k].value.strip() == "*")):
        k += 1
    if k < n and tokens[k].kind == CMD:          # \newcommand\foo / \def\foo
        k += 1
    elif "environment" not in name.lower() and name not in ("def", "gdef", "edef", "xdef"):
        want += 1                                # \newcommand{\foo}: the name is a group too
    while want and k < n:
        t = tokens[k]
        if t.is_char("{"):
            depth = 0
            while k < n:
                if tokens[k].is_char("{"):
                    depth += 1
                elif tokens[k].is_char("}"):
                    depth -= 1
                    if depth == 0:
                        break
                k += 1
            if k >= n:
                return i + 1
            want -= 1
            k += 1
        elif t.kind in (WS, TEXT, SPECIAL, PARAM) and not t.is_char("}"):
            k += 1                               # [n][default] / #1#2 parameter text
        else:
            return i + 1
    return k if want == 0 else i + 1


def _unmatched_begins(tokens: list[Token]) -> set[int]:
    r"""Indices of \begin{X} that no later \end{X} closes (paired innermost-first, like LaTeX)."""
    open_: dict[str, list[int]] = {}
    for i, t in enumerate(tokens):
        if t.kind == CMD and t.value in ("begin", "end"):
            name, _ = _env_name(tokens, i)
            if name is None:
                continue
            if t.value == "begin":
                open_.setdefault(name, []).append(i)
            elif open_.get(name):
                open_[name].pop()
    return {i for stack in open_.values() for i in stack}


def build(tokens: list[Token], warnings: list[dict] | None = None,
          closable: Callable[[str], bool] | None = None,
          result_level: Callable[[str], bool] | None = None) -> list[Node]:
    """`closable(name)`: an unclosed env of this name is closed at the next sectioning command.
    `result_level(name)`: theorem-like/proof envs; an unclosed one is also closed at the next
    \\begin of another result-level env."""
    warn = warnings.append if warnings is not None else (lambda w: None)
    stack: list[_Frame] = [_Frame("root", 0, 0)]
    i, n = 0, len(tokens)
    unmatched = _unmatched_begins(tokens) if (closable or result_level) else set()

    def auto_close(pred: Callable[[_Frame], bool], at: Token, why: str) -> None:
        k = next((k for k in range(1, len(stack)) if stack[k].kind == "env" and stack[k].unmatched
                  and pred(stack[k])), None)
        if k is None:
            return
        while len(stack) > k:
            fr = stack.pop()
            ft = tokens[fr.start]
            what = "'{'" if fr.kind == "group" else f"\\begin{{{fr.name}}}"
            warn({"file": ft.file, "line": ft.line,
                  "message": f"{what} never closed; closed at {why} ({at.file}:{at.line})"})
            stack[-1].children.append(close(fr, i))

    def close(frame: _Frame, end: int) -> Node:
        if frame.kind == "group":
            return Group(frame.children, tokens[frame.start:end])
        t0 = tokens[frame.start]
        body_end = end
        # body ends before the \end{name} header if present
        k = end - 1
        while k > frame.body_start and not tokens[k].is_cmd("end"):
            k -= 1
        if k > frame.body_start and tokens[k].is_cmd("end"):
            body_end = k
        return Env(frame.name, frame.children, tokens[frame.start:end],
                   tokens[frame.body_start:body_end], t0.file, t0.line)

    code_until = 0                 # tokens before this index are a definition body (see _DEFINERS)
    while i < n:
        t = tokens[i]
        top = stack[-1]
        if t.kind == CMD and t.value in _DEFINERS and i >= code_until:
            code_until = _definition_end(tokens, i)
        if i < code_until and t.kind != SPECIAL:
            top.children.append(t)             # \begin/\end/math delimiters inside code stay tokens
            i += 1
            continue
        if t.kind == SPECIAL and t.value == "{":
            stack.append(_Frame("group", i, i + 1))
            i += 1
            continue
        if t.kind == SPECIAL and t.value == "}":
            if top.kind == "group":
                stack.pop()
                stack[-1].children.append(close(top, i + 1))
            else:
                warn({"file": t.file, "line": t.line, "message": "unmatched '}' ignored"})
            i += 1
            continue
        if t.kind == CMD and t.value in SECTIONING and closable:
            auto_close(lambda fr: closable(fr.name), t, f"\\{t.value}")
            top = stack[-1]
        if t.kind == CMD and t.value == "begin":
            name, j = _env_name(tokens, i)
            if name is None:
                top.children.append(t)
                i += 1
                continue
            if result_level and result_level(name):
                auto_close(lambda fr: result_level(fr.name), t, f"\\begin{{{name}}}")
                top = stack[-1]
            if name in MATH_ENVS:
                end = _find_env_end(tokens, j, name)
                if end is None:
                    warn({"file": t.file, "line": t.line, "message": f"\\begin{{{name}}} never closed"})
                    end_body, end = n, n
                else:
                    end_body, end = end
                top.children.append(Math(name not in ("math",), name, tokens[j:end_body],
                                         tokens[i:end], t.file, t.line))
                i = end
                continue
            stack.append(_Frame("env", i, j, name, unmatched=i in unmatched))
            i = j
            continue
        if t.kind == CMD and t.value == "end":
            name, j = _env_name(tokens, i)
            idx = next((k for k in range(len(stack) - 1, 0, -1)
                        if stack[k].kind == "env" and stack[k].name == name), None)
            if name is None or idx is None:
                warn({"file": t.file, "line": t.line, "message": f"\\end{{{name}}} without matching \\begin; ignored"})
                i = j
                continue
            while len(stack) - 1 > idx:
                fr = stack.pop()
                ft = tokens[fr.start]
                what = "'{'" if fr.kind == "group" else f"\\begin{{{fr.name}}}"
                warn({"file": ft.file, "line": ft.line, "message": f"{what} not closed before \\end{{{name}}}"})
                stack[-1].children.append(close(fr, i))
            fr = stack.pop()
            stack[-1].children.append(close(fr, j))
            i = j
            continue
        if t.kind == SPECIAL and t.value == "$":
            display = i + 1 < n and tokens[i + 1].is_char("$")
            start = i + 2 if display else i + 1
            end = _find_dollar(tokens, start, display)
            if end is None:
                warn({"file": t.file, "line": t.line, "message": "unclosed $ math; rendered as text"})
                top.children.append(t)
                i += 1
                continue
            stop = end + (2 if display else 1)
            top.children.append(Math(display, None, tokens[start:end], tokens[i:stop], t.file, t.line))
            i = stop
            continue
        if t.kind == CMD and t.value in ("(", "["):
            closer = ")" if t.value == "(" else "]"
            end = _find_closer(tokens, i + 1, t.value, closer)
            if end is None:
                warn({"file": t.file, "line": t.line, "message": f"\\{t.value} never closed; rendered as text"})
                top.children.append(t)
                i += 1
                continue
            top.children.append(Math(t.value == "[", None, tokens[i + 1:end], tokens[i:end + 1],
                                     t.file, t.line))
            i = end + 1
            continue
        top.children.append(t)
        i += 1

    while len(stack) > 1:
        fr = stack.pop()
        ft = tokens[fr.start]
        what = "'{'" if fr.kind == "group" else f"\\begin{{{fr.name}}}"
        warn({"file": ft.file, "line": ft.line, "message": f"{what} never closed"})
        stack[-1].children.append(close(fr, n))
    return stack[0].children


def _find_closer(tokens: list[Token], k: int, opener: str, closer: str) -> int | None:
    r"""Matching \) / \] ; a nested \( inside \text{...} opens a new level."""
    depth = 0
    while k < len(tokens):
        if tokens[k].is_cmd(opener):
            depth += 1
        elif tokens[k].is_cmd(closer):
            if depth == 0:
                return k
            depth -= 1
        k += 1
    return None


def _find_env_end(tokens: list[Token], j: int, name: str) -> tuple[int, int] | None:
    depth = 1
    k = j
    while k < len(tokens):
        t = tokens[k]
        if t.kind == CMD and t.value in ("begin", "end"):
            nm, after = _env_name(tokens, k)
            if nm == name:
                depth += 1 if t.value == "begin" else -1
                if depth == 0:
                    return k, after
            k = after if nm is not None else k + 1
            continue
        k += 1
    return None


def _find_dollar(tokens: list[Token], start: int, display: bool) -> int | None:
    depth = 0
    k = start
    while k < len(tokens):
        t = tokens[k]
        if t.kind == PAR and not display:
            return None
        if t.kind == SPECIAL:
            if t.value == "{":
                depth += 1
            elif t.value == "}":
                depth -= 1
                if depth < 0:
                    return None
            elif t.value == "$" and depth == 0:
                if display:
                    if k + 1 < len(tokens) and tokens[k + 1].is_char("$"):
                        return k
                else:
                    return k
        k += 1
    return None
