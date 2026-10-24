"""Citations without running BibTeX: a minimal .bib reader, \\bibitem labels, author-year text.

`\\cite`-like commands render as "[Author Year]" (`\\citet`/`\\textcite`: "Author (Year)") when the
key is in a .bib file named by `\\bibliography` / `\\addbibresource`, as "[n]" (or the \\bibitem's
optional label) for a `thebibliography` list, and as "[key]" otherwise.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from .tokenizer import CMD, Token

MONTHS = {m: m.capitalize() for m in ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug",
                                       "sep", "oct", "nov", "dec")}
_ACCENT_MARKS = {"'": "\u0301", "`": "\u0300", "^": "\u0302", '"': "\u0308", "~": "\u0303",
                 "=": "\u0304", ".": "\u0307", "u": "\u0306", "v": "\u030c", "H": "\u030b",
                 "c": "\u0327", "k": "\u0328", "r": "\u030a"}
_LETTERS = {"ss": "ß", "ae": "æ", "AE": "Æ", "oe": "œ", "OE": "Œ", "o": "ø", "O": "Ø", "l": "ł",
            "L": "Ł", "aa": "å", "AA": "Å", "i": "ı", "&": "&", "%": "%", "_": "_", "$": "$"}
_ACCENT_RE = re.compile(r"\\([`'^\"~=.]|[uvHckr](?![A-Za-z]))\s*(?:\{\s*(\\?[A-Za-z])\s*\}|(\\?[A-Za-z]))")
_LETTER_RE = re.compile(r"\\(ss|ae|AE|oe|OE|aa|AA|[oOlLi](?![A-Za-z])|[&%_$])\s*(?:\{\})?")
_CMD_RE = re.compile(r"\\[A-Za-z]+\*?\s*")


def tex_to_text(s: str) -> str:
    """Plain text of a BibTeX field: accents to Unicode, braces and formatting commands dropped."""
    def accent(m: re.Match) -> str:
        base = (m.group(2) or m.group(3) or "").lstrip("\\")
        base = {"i": "i", "j": "j"}.get(base, base)
        return unicodedata.normalize("NFC", base + _ACCENT_MARKS[m.group(1)])
    s = _ACCENT_RE.sub(accent, s)
    s = _LETTER_RE.sub(lambda m: _LETTERS[m.group(1)], s)
    s = s.replace("\\LaTeX", "LaTeX").replace("\\TeX", "TeX")
    s = s.replace("---", "—").replace("--", "–").replace("~", "\u00a0")
    s = _CMD_RE.sub("", s)
    s = s.replace("{", "").replace("}", "")
    return re.sub(r"\s+", " ", s).strip()


@dataclass
class BibEntry:
    key: str
    type: str
    fields: dict[str, str] = field(default_factory=dict)

    def get(self, name: str) -> str:
        return tex_to_text(self.fields.get(name, ""))

    @property
    def year(self) -> str:
        y = self.get("year") or self.get("date")[:4]
        return y or "n.d."

    def last_names(self) -> list[str]:
        raw = self.fields.get("author") or self.fields.get("editor") or ""
        names = [n.strip() for n in re.split(r"\s+and\s+", raw.replace("\n", " ")) if n.strip()]
        out = []
        for n in names:
            if n.lower() == "others":
                out.append("others")
            elif n.startswith("{") and n.endswith("}"):   # corporate author
                out.append(tex_to_text(n))
            elif "," in n:
                out.append(tex_to_text(n.split(",")[0]))
            else:
                words = _split_words(n)
                lower = [k for k, w in enumerate(words[:-1]) if w[:1].islower()]   # von part
                out.append(tex_to_text(" ".join(words[lower[0]:] if lower else words[-1:])))
        return out

    def author_label(self) -> str:
        names = self.last_names()
        if not names:
            return self.get("title")[:30] or self.key
        if len(names) == 1:
            return names[0]
        if len(names) == 2 and names[1] != "others":
            return f"{names[0]} and {names[1]}"
        return f"{names[0]} et al."

    def full_authors(self) -> str:
        raw = self.fields.get("author") or self.fields.get("editor") or ""
        names = [n.strip() for n in re.split(r"\s+and\s+", raw.replace("\n", " ")) if n.strip()]
        out = []
        for n in names:
            if "," in n and not (n.startswith("{") and n.endswith("}")):
                last, first = n.split(",", 1)
                n = f"{first.strip()} {last.strip()}"
            out.append(tex_to_text(n))
        if len(out) > 2:
            return ", ".join(out[:-1]) + ", and " + out[-1]
        return " and ".join(out)


def _split_words(name: str) -> list[str]:
    words, depth, cur = [], 0, ""
    for ch in name:
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
        if ch.isspace() and depth == 0:
            if cur:
                words.append(cur)
            cur = ""
        else:
            cur += ch
    if cur:
        words.append(cur)
    return words


def parse_bibtex(text: str) -> dict[str, BibEntry]:
    entries: dict[str, BibEntry] = {}
    strings: dict[str, str] = dict(MONTHS)
    i, n = 0, len(text)
    while True:
        i = text.find("@", i)
        if i < 0:
            break
        m = re.compile(r"@\s*([A-Za-z]+)\s*([{(])").match(text, i)
        if not m:
            i += 1
            continue
        typ = m.group(1).lower()
        close = "}" if m.group(2) == "{" else ")"
        j = m.end()
        if typ in ("comment", "preamble"):
            i = _skip_balanced(text, j - 1)
            continue
        if typ == "string":
            name_m = re.compile(r"\s*([A-Za-z][\w:.-]*)\s*=\s*").match(text, j)
            if name_m:
                val, k = _value(text, name_m.end(), strings)
                strings[name_m.group(1).lower()] = val
                i = k
            else:
                i = j
            continue
        key_m = re.compile(r"\s*([^,\s{}()]+)\s*,").match(text, j)
        if not key_m:
            i = j
            continue
        entry = BibEntry(key_m.group(1), typ)
        k = key_m.end()
        while k < n:
            fm = re.compile(r"\s*([A-Za-z][\w:.+-]*)\s*=\s*").match(text, k)
            if not fm:
                break
            val, k = _value(text, fm.end(), strings)
            entry.fields[fm.group(1).lower()] = val
            sep = re.compile(r"\s*,").match(text, k)
            if not sep:
                break
            k = sep.end()
        end = text.find(close, k)
        entries.setdefault(entry.key, entry)
        i = end + 1 if end >= 0 else n
    return entries


def _skip_balanced(text: str, j: int) -> int:
    depth = 0
    for k in range(j, len(text)):
        if text[k] in "{(":
            depth += 1
        elif text[k] in "})":
            depth -= 1
            if depth == 0:
                return k + 1
    return len(text)


def _value(text: str, k: int, strings: dict[str, str]) -> tuple[str, int]:
    """A field value: {..} | ".." | number | macro, joined with #."""
    parts = []
    n = len(text)
    while k < n:
        while k < n and text[k].isspace():
            k += 1
        if k >= n:
            break
        c = text[k]
        if c == "{":
            end = _skip_balanced(text, k)
            parts.append(text[k + 1:end - 1])
            k = end
        elif c == '"':
            depth, e = 0, k + 1
            while e < n and not (text[e] == '"' and depth == 0):
                depth += {"{": 1, "}": -1}.get(text[e], 0)
                e += 1
            parts.append(text[k + 1:e])
            k = e + 1
        else:
            m = re.compile(r"[\w:.+-]+").match(text, k)
            if not m:
                break
            word = m.group(0)
            parts.append(word if word.isdigit() else strings.get(word.lower(), word))
            k = m.end()
        m = re.compile(r"\s*#").match(text, k)
        if not m:
            break
        k = m.end()
    return "".join(parts), k


def parse_biblatex_bbl(text: str) -> dict[str, BibEntry]:
    """Entries of a biblatex/biber .bbl (\\entry{key}{type}..\\endentry): authors, title, year, venue."""
    out: dict[str, BibEntry] = {}
    for m in re.finditer(r"\\entry\{([^}]*)\}\{([^}]*)\}(.*?)\\endentry", text, re.S):
        e = BibEntry(m.group(1), m.group(2))
        body = m.group(3)
        names = re.search(r"\\name\{(?:author|editor)\}\{\d+\}\{[^}]*\}\{(.*?)\n\s*\}", body, re.S)
        if names:
            fams = re.findall(r"family=\{([^}]*)\}", names.group(1))
            givens = re.findall(r"given=\{([^}]*)\}", names.group(1))
            people = [f"{f}, {givens[k]}" if k < len(givens) else f for k, f in enumerate(fams)]
            e.fields["author"] = " and ".join(people)
        for fm in re.finditer(r"\\field\{(\w+)\}\{", body):
            end = _skip_balanced(body, fm.end() - 1)
            name = {"journaltitle": "journal", "labelyear": "year"}.get(fm.group(1), fm.group(1))
            e.fields.setdefault(name, body[fm.end():end - 1])
        out.setdefault(e.key, e)
    return out


@dataclass
class BibItem:
    key: str
    number: int
    label: str | None        # \bibitem[label]{key}
    author: str = ""
    year: str = ""


_NATBIB_LABEL = re.compile(r"^(.*?)\s*\((\d{4}[a-z]?|n\.d\.)\)(.*)$", re.S)


@dataclass
class Bibliography:
    entries: dict[str, BibEntry] = field(default_factory=dict)
    items: dict[str, BibItem] = field(default_factory=dict)
    cited: list[str] = field(default_factory=list)
    cite_all: bool = False
    warnings: list[dict] = field(default_factory=list)

    @classmethod
    def load(cls, root: Path | None, bib_files: list[str], tokens: list[Token],
             main: Path | None = None) -> "Bibliography":
        b = cls()
        b._collect_bibitems(tokens)
        bbl = main.with_suffix(".bbl") if main is not None else None
        if bbl is not None and bbl.is_file():
            text = bbl.read_text(encoding="utf-8", errors="replace")
            if "\\entry{" in text and "biblatex" in text[:400]:
                b.entries.update(parse_biblatex_bbl(text))
        for name in bib_files:
            if root is None:
                break
            path = next((p for p in (root / name, root / (name + ".bib")) if p.is_file()), None)
            if path is None:
                if not b.items and not b.entries:   # a .bbl stands in for the .bib
                    b.warnings.append({"file": "", "line": 0, "message": f"bibliography file {name} not found"})
                continue
            for k, e in parse_bibtex(path.read_text(encoding="utf-8", errors="replace")).items():
                b.entries.setdefault(k, e)
        return b

    def _collect_bibitems(self, tokens: list[Token]) -> None:
        from .macros import read_argument, read_optional
        from .tokenizer import join
        num = 0
        toks = list(tokens)
        for i, t in enumerate(toks):
            if t.kind == CMD and t.value == "begin":
                arg, _ = read_argument(toks, i + 1)
                if arg and join(arg).strip() == "thebibliography":
                    num = 0
            if t.kind == CMD and t.value == "bib":      # amsrefs \bib{key}{type}{fields}: label = key
                key, _ = read_argument(toks, i + 1)
                k = join(key or []).strip()
                if k:
                    num += 1
                    self.items.setdefault(k, BibItem(k, num, k))
                continue
            if t.kind == CMD and t.value == "bibitem":
                opt, j = read_optional(toks, i + 1)
                key, _ = read_argument(toks, j)
                k = join(key or []).strip()
                num += 1
                label = tex_to_text(join(opt)) if opt is not None else None
                item = BibItem(k, num, label)
                if label and (m := _NATBIB_LABEL.match(label)):
                    item.author, item.year = m.group(1).strip(), m.group(2)
                self.items.setdefault(k, item)

    def cite(self, key: str) -> None:
        if key == "*":
            self.cite_all = True
        elif key not in self.cited:
            self.cited.append(key)

    def known(self, key: str) -> bool:
        return key in self.entries or key in self.items

    def parts(self, key: str) -> tuple[str, str] | None:
        """(author, year) if known, else None (numeric or unknown)."""
        if key in self.entries:
            e = self.entries[key]
            return e.author_label(), e.year
        item = self.items.get(key)
        if item and item.author:
            return item.author, item.year
        return None

    def numeric(self, key: str) -> str:
        item = self.items.get(key)
        if item is None:
            return key
        return item.label if item.label and not item.author else str(item.number)

    def listed_entries(self) -> list[BibEntry]:
        keys = list(self.entries) if self.cite_all else [k for k in self.cited if k in self.entries]
        es = [self.entries[k] for k in keys]
        return sorted(es, key=lambda e: (_sort_key(e.author_label()), e.year, _sort_key(e.get("title"))))


_FOLD = str.maketrans({"ø": "o", "Ø": "O", "æ": "ae", "Æ": "AE", "œ": "oe", "Œ": "OE", "ß": "ss",
                       "ł": "l", "Ł": "L", "ı": "i"})


def _sort_key(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.translate(_FOLD))
    return "".join(c for c in s if not unicodedata.combining(c)).lower()
