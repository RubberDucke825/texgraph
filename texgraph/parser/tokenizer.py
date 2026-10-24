"""LaTeX tokenizer: source text -> flat list of tokens carrying file + 1-based line.

Comments are dropped here (an unescaped % eats the rest of the line, the newline and the
next line's leading blanks, as TeX does). Each token keeps its source text in `src`, so a
token slice can be joined back into valid TeX (used for math and for *_tex fields).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, replace

CMD = "cmd"        # \name (letters) or \x (control symbol); value = name without backslash
TEXT = "text"      # run of ordinary characters
SPECIAL = "special"  # one of { } [ ] $ & ^ _ ~ #
PARAM = "param"    # #1 .. #9 (and ##)
WS = "ws"          # whitespace without a blank line
PAR = "par"        # whitespace containing a blank line
VERB = "verb"      # \verb|..| or a verbatim-like environment; value = literal content

VERBATIM_ENVS = ("verbatim", "verbatim*", "Verbatim", "lstlisting", "minted", "comment")

_SPECIALS = set("{}[]$&^_~#")
_TEXT_RE = re.compile(r"[^\\{}\[\]$&^_~#% \t\r\n\f]+")   # other Unicode spaces are text
_WS_RE = re.compile(r"[ \t\r\n\f]+")
_LETTERS_RE = re.compile(r"[A-Za-z]+")
_LETTERS_AT_RE = re.compile(r"[A-Za-z@]+")
_AFTER_WORD_RE = re.compile(r"[ \t]*(?:\r?\n[ \t]*)?")


_INLINE_VERB = {"verb", "Verb", "lstinline", "mintinline", "mint"}


def _inline_verb(text: str, j: int, name: str) -> tuple[str, int] | None:
    """\\verb|x|, \\verb*|x|, \\Verb[opts]|x|, \\lstinline[opts]{x}, \\mintinline[opts]{lang}|x|.
    Returns (content, end index) or None if no delimiter follows."""
    n = len(text)
    if j < n and text[j] == "*" and name in ("verb", "Verb"):
        j += 1
    if name != "verb" and j < n and text[j] == "[":
        e = text.find("]", j)
        if e < 0:
            return None
        j = e + 1
    if name in ("mintinline", "mint"):
        if j >= n or text[j] != "{":
            return None
        e = text.find("}", j)
        if e < 0:
            return None
        j = e + 1
    if j >= n or text[j] in " \t\n":
        return None
    if text[j] == "{":
        if name == "verb":
            return None
        e = text.find("}", j + 1)
    else:
        e = text.find(text[j], j + 1)
    if e < 0 or "\n" in text[j + 1:e]:
        return None
    return text[j + 1:e], e + 1


@dataclass(frozen=True, slots=True)
class Token:
    kind: str
    value: str
    src: str
    file: str
    line: int

    def at(self, file: str, line: int) -> "Token":
        return replace(self, file=file, line=line)

    def is_cmd(self, *names: str) -> bool:
        return self.kind == CMD and (not names or self.value in names)

    def is_char(self, ch: str) -> bool:
        return self.kind == SPECIAL and self.value == ch


def tokenize(text: str, file: str = "", line: int = 1, at_letter: bool = False) -> list[Token]:
    """`at_letter`: treat @ as a letter (as in .sty files); \\makeatletter/\\makeatother toggle it."""
    out: list[Token] = []
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c == "%":
            j = text.find("\n", i)
            if j < 0:
                break
            line += 1
            i = j + 1
            while i < n and text[i] in " \t":
                i += 1
            continue
        if c == "\\":
            if i + 1 >= n:
                out.append(Token(TEXT, "\\", "\\", file, line))
                break
            m = (_LETTERS_AT_RE if at_letter else _LETTERS_RE).match(text, i + 1)
            if m:
                name = m.group(0)
                j = m.end()
                tail = _AFTER_WORD_RE.match(text, j)
                k = tail.end()
                # do not swallow a newline that starts a blank line (paragraph break)
                if "\n" in tail.group(0) and k < n and text[k] == "\n":
                    k = j + tail.group(0).index("\n")
                src = text[i:k]
                if name in _INLINE_VERB:
                    got = _inline_verb(text, j, name)
                    if got is not None:
                        body, end = got
                        out.append(Token(VERB, body, text[i:end], file, line))
                        line += text.count("\n", i, end)
                        i = end
                        continue
                if name == "begin":
                    env = re.match(r"\s*\{([A-Za-z*]+)\}", text[j:])
                    if env and env.group(1) in VERBATIM_ENVS:
                        endtag = "\\end{" + env.group(1) + "}"
                        body_start = j + env.end()
                        end = text.find(endtag, body_start)
                        if end < 0:
                            end = n
                        body = text[body_start:end]
                        full = text[i:end + len(endtag)]
                        name_ = env.group(1)
                        end_line = line + full.count("\n")
                        # marker tokens have empty src so join() reproduces the source once
                        out.append(Token(CMD, "begin", "", file, line))
                        out.append(Token(SPECIAL, "{", "", file, line))
                        out.append(Token(TEXT, name_, "", file, line))
                        out.append(Token(SPECIAL, "}", "", file, line))
                        out.append(Token(VERB, body, full, file, line))
                        out.append(Token(CMD, "end", "", file, end_line))
                        out.append(Token(SPECIAL, "{", "", file, end_line))
                        out.append(Token(TEXT, name_, "", file, end_line))
                        out.append(Token(SPECIAL, "}", "", file, end_line))
                        line += full.count("\n")
                        i = end + len(endtag)
                        continue
                if name in ("makeatletter", "makeatother"):
                    at_letter = name == "makeatletter"
                out.append(Token(CMD, name, src, file, line))
                line += src.count("\n")
                i = k
            else:
                ch = text[i + 1]
                out.append(Token(CMD, ch, "\\" + ch, file, line))
                if ch == "\n":
                    line += 1
                i += 2
            continue
        if c in _SPECIALS:
            if c == "#" and i + 1 < n and (text[i + 1].isdigit() or text[i + 1] == "#"):
                out.append(Token(PARAM, text[i + 1], text[i:i + 2], file, line))
                i += 2
                continue
            out.append(Token(SPECIAL, c, c, file, line))
            i += 1
            continue
        if c in " \t\r\n\f":
            m = _WS_RE.match(text, i)
            ws = m.group(0)
            kind = PAR if ws.count("\n") >= 2 else WS
            out.append(Token(kind, ws, ws, file, line))
            line += ws.count("\n")
            i = m.end()
            continue
        m = _TEXT_RE.match(text, i)
        out.append(Token(TEXT, m.group(0), m.group(0), file, line))
        i = m.end()
    return out


def join(tokens: list[Token]) -> str:
    """Join token sources back into TeX, inserting a space where a control word would
    otherwise run into a following letter (needed after macro expansion)."""
    parts: list[str] = []
    prev: Token | None = None
    for t in tokens:
        if (prev is not None and prev.kind == CMD and prev.src[-1:].isalpha()
                and prev.value[:1].isalpha() and t.src[:1].isalpha()):
            parts.append(" ")
        parts.append(t.src)
        prev = t
    return "".join(parts)
