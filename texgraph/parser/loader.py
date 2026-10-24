"""Find the main file and splice \\input / \\include / \\includeonly into one token stream."""
from __future__ import annotations

import fnmatch
import logging
from dataclasses import dataclass, field
from pathlib import Path

from .tokenizer import CMD, PAR, SPECIAL, TEXT, WS, Token, tokenize

log = logging.getLogger(__name__)

_DEP_SUFFIX = {"bibliography": ".bib", "addbibresource": "", "usepackage": ".sty",
               "documentclass": ".cls"}


class BookError(Exception):
    pass


@dataclass
class Loaded:
    root: Path                      # book directory
    main: Path                      # main .tex file
    tokens: list[Token]
    files: list[str] = field(default_factory=list)    # relative paths, in load order
    warnings: list[dict] = field(default_factory=list)


def find_main(target: Path) -> tuple[Path, Path]:
    """Return (book_root, main_file) for a book directory or a .tex path."""
    target = target.expanduser().resolve()
    if target.is_file():
        return target.parent, target
    if not target.is_dir():
        raise BookError(f"{target} is neither a directory nor a .tex file")
    main = target / "main.tex"
    if main.is_file():
        return target, main
    candidates = [p for p in sorted(target.glob("*.tex"))
                  if "\\documentclass" in _strip_comments(p.read_text(errors="replace"))]
    if len(candidates) == 1:
        return target, candidates[0]
    if not candidates:
        raise BookError(f"no main.tex and no .tex file with \\documentclass in {target}")
    names = ", ".join(p.name for p in candidates)
    raise BookError(f"several .tex files contain \\documentclass ({names}); pass the main file")


def _strip_comments(text: str) -> str:
    return "\n".join(_cut_comment(line) for line in text.splitlines())


def _cut_comment(line: str) -> str:
    i = 0
    while True:
        j = line.find("%", i)
        if j < 0:
            return line
        k = j - 1
        bs = 0
        while k >= 0 and line[k] == "\\":
            bs += 1
            k -= 1
        if bs % 2 == 0:
            return line[:j]
        i = j + 1


def _read_braced_name(tokens: list[Token], i: int) -> tuple[str | None, int]:
    """Read `{name}` (or a bare word for \\input name) starting at tokens[i]."""
    while i < len(tokens) and tokens[i].kind == WS:
        i += 1
    if i < len(tokens) and tokens[i].is_char("{"):
        j = i + 1
        parts = []
        while j < len(tokens) and not tokens[j].is_char("}"):
            parts.append(tokens[j].src)
            j += 1
        return "".join(parts).strip(), j + 1
    if i < len(tokens) and tokens[i].kind == TEXT:
        return tokens[i].value, i + 1
    return None, i


def _render_time(name: str) -> bool:
    """An include left for the renderer: a macro parameter (`#1.tex` inside a \\newcommand body, resolved
    when the macro is expanded) or an xfig `.pdf_t` overlay (rendered as its PDF image)."""
    return "#" in name or name.strip().endswith(".pdf_t")


def resolve_tex(root: Path, base_dir: Path, name: str, extra: list[str] = ()) -> Path | None:
    name = name.strip().strip('"')
    for d in (root, base_dir, *(root / e for e in extra)):
        for cand in (d / name, d / (name + ".tex")):
            if cand.is_file():
                return cand
    return None


# \if... control sequences that are macros taking arguments (etoolbox, ifthen, amsmath), not TeX
# conditionals: they have no matching \fi
_NOT_CONDITIONALS = {
    "iff", "ifthenelse", "ifdef", "ifndef", "ifundef", "ifcsdef", "ifcsundef", "ifdefmacro",
    "ifdefparam", "ifdefprotected", "ifdefempty", "ifcsempty", "ifdefvoid", "ifcsvoid", "ifdefequal",
    "ifcsequal", "ifdefstring", "ifcsstring", "ifstrequal", "ifstrempty", "ifblank", "ifnumcomp",
    "ifnumequal", "ifnumgreater", "ifnumless", "ifnumodd", "ifdimcomp", "ifdimequal", "ifdimgreater",
    "ifdimless", "ifboolexpr", "ifboolexpe", "ifbool", "ifnotbool", "iftoggle", "ifnottoggle",
    "ifcommand", "ifinlist", "ifinlistcs", "ifdefcounter", "ifcscounter", "ifltxcounter",
    "ifdeflength", "ifcslength", "ifdefdimen", "ifcsdimen", "ifpatchable", "ifrmnum", "ifcsmacro",
    "ifcsparam", "ifcsprotected", "ifdefltxprotect", "ifcsltxprotect", "ifstrequal", "ifpackageloaded",
    "ifclassloaded", "ifpackagelater", "ifclasslater", "ifboolean", "ifEqual", "iflanguage",
}


def strip_conditionals(toks: list[Token], flags: dict[str, bool], warnings: list[dict]) -> list[Token]:
    """Drop the false branch of \\iffalse / \\iftrue and of \\newif flags (\\ifdraft after
    \\draftfalse); \\newif and the \\Xtrue / \\Xfalse switches themselves are removed. Other
    conditionals pass through untouched. An unterminated evaluated conditional leaves the file as is."""
    if not any(t.kind == CMD and (t.value in ("iffalse", "iftrue", "newif") or t.value[2:] in flags)
               for t in toks):
        return toks
    out: list[Token] = []
    stack: list[list] = []          # [kind, value]: kind = known | unknown | inert
    skipping = False

    def recompute() -> bool:
        return any(e[0] == "known" and not e[1] for e in stack)

    def prev(k: int) -> int:
        """Index of the previous token that is not a space or a lone '='."""
        k -= 1
        while k >= 0 and (toks[k].kind == WS or (toks[k].kind == TEXT and toks[k].value.strip() == "=")):
            k -= 1
        return k

    def being_defined(k: int) -> bool:
        """\\let\\ifX\\iftrue, \\def\\ifX: the \\if token is an operand, not a conditional."""
        p1 = prev(k)
        if p1 < 0 or toks[p1].kind != CMD:
            return False
        if toks[p1].value in ("let", "def", "gdef", "edef", "xdef", "newif", "global", "renewcommand",
                              "newcommand", "providecommand"):
            return True
        p2 = prev(p1)
        return p2 >= 0 and toks[p2].kind == CMD and toks[p2].value == "let"

    i = 0
    while i < len(toks):
        t = toks[i]
        v = t.value if t.kind == CMD else None
        if v == "newif":
            j = i + 1
            while j < len(toks) and toks[j].kind == WS:
                j += 1
            if j < len(toks) and toks[j].kind == CMD and toks[j].value.startswith("if"):
                flags.setdefault(toks[j].value[2:], False)
                i = j + 1
                continue
        if v and v.endswith(("true", "false")):
            base = v[:-4] if v.endswith("true") else v[:-5]
            if base in flags and base:
                if not skipping:
                    flags[base] = v.endswith("true")
                i += 1
                continue
        if v and v.startswith("if") and v not in _NOT_CONDITIONALS:
            if being_defined(i):
                if not skipping:
                    out.append(t)
                i += 1
                continue
            if skipping:
                stack.append(["inert", None])
            elif v in ("iftrue", "iffalse") or v[2:] in flags:
                stack.append(["known", v == "iftrue" or flags.get(v[2:], False), t])
                skipping = recompute()
            else:
                stack.append(["unknown", None])
                out.append(t)
            i += 1
            continue
        if v in ("else", "or") and stack:
            top = stack[-1]
            if top[0] == "known" and v == "else":
                top[1] = not top[1]
                skipping = recompute()
            elif top[0] == "unknown" and not skipping:
                out.append(t)
            i += 1
            continue
        if v == "fi" and stack:
            top = stack.pop()
            if top[0] == "unknown" and not skipping:
                out.append(t)
            skipping = recompute()
            i += 1
            continue
        if not skipping:
            out.append(t)
        i += 1
    open_known = [e for e in stack if e[0] == "known"]
    if open_known:
        t0 = open_known[0][2]
        warnings.append({"file": t0.file, "line": t0.line,
                         "message": f"\\{t0.value} without matching \\fi; conditional ignored"})
        return toks
    return out


def _strip_preamble(toks: list[Token]) -> list[Token]:
    """A sub-document (subfiles / standalone) keeps only its document body when inlined."""
    if not any(t.kind == CMD and t.value == "documentclass" for t in toks[:2000]):
        return toks
    start = end = None
    for k, t in enumerate(toks):
        if t.kind == CMD and t.value in ("begin", "end"):
            name, after = _read_braced_name(toks, k + 1)
            if name == "document":
                if t.value == "begin" and start is None:
                    start = after
                elif t.value == "end":
                    end = k
    if start is None:
        return toks
    return toks[start:end if end is not None else len(toks)]


_IMPORT_CMDS = {"import": False, "subimport": True, "inputfrom": False, "subinputfrom": True,
                "includefrom": False, "subincludefrom": True}


def load(target: Path, main: Path | None = None, exclude: list[str] = ()) -> Loaded:
    """`main` overrides main-file detection (texgraph.toml `main`); `exclude` holds globs (relative
    to the book) of files that are never spliced in."""
    if main is not None:
        root, main = Path(target).expanduser().resolve(), main
    else:
        root, main = find_main(target)
    loaded = Loaded(root=root, main=main, tokens=[])
    includeonly: set[str] | None = None
    stack: list[Path] = []
    search: list[str] = []          # \input@path and \graphicspath directories
    flags: dict[str, bool] = {"pdf": True}     # \newif switches; \ifpdf (ifpdf package) is true

    def rel(p: Path) -> str:
        try:
            return str(p.relative_to(root))
        except ValueError:
            return str(p)

    def splice(path: Path) -> list[Token]:
        nonlocal includeonly
        r = rel(path)
        if r not in loaded.files:
            loaded.files.append(r)
        stack.append(path)
        toks = tokenize(path.read_text(encoding="utf-8", errors="replace"), r,
                        at_letter=path.suffix in (".sty", ".cls"))
        if path != main:
            toks = _strip_preamble(toks)
        toks = strip_conditionals(toks, flags, loaded.warnings)
        out: list[Token] = []
        i = 0
        while i < len(toks):
            t = toks[i]
            if t.kind == CMD and t.value in ("def", "gdef") and i + 1 < len(toks) \
                    and toks[i + 1].is_cmd("input@path"):
                body, _ = _read_braced_name(toks, i + 2)
                search.extend(d.strip("{}") for d in (body or "").split("}") if d.strip("{} "))
            if t.kind == CMD and t.value == "graphicspath":
                body, _ = _read_braced_name(toks, i + 1)
                search.extend(d.strip("{}") for d in (body or "").split("}") if d.strip("{} "))
            if t.kind == CMD and t.value == "bibliography" and path == main:
                # no .bib shipped (typical arXiv source): use the compiled .bbl like LaTeX would
                names, j = _read_braced_name(toks, i + 1)
                bbl = main.with_suffix(".bbl")
                if names is not None and bbl.is_file() and not any(
                        (root / (n.strip() + ".bib")).is_file() or (root / n.strip()).is_file()
                        for n in names.split(",") if n.strip()):
                    out.extend(toks[i:j])
                    bbl_toks = tokenize(bbl.read_text(encoding="utf-8", errors="replace"), rel(bbl))
                    if any(bt.kind == CMD and bt.value == "bibitem" for bt in bbl_toks):
                        out.extend(bbl_toks)
                        if rel(bbl) not in loaded.files:
                            loaded.files.append(rel(bbl))
                    i = j
                    continue
            if t.kind == CMD and t.value in _IMPORT_CMDS:
                star_j = i + 1
                if star_j < len(toks) and toks[star_j].kind == TEXT and toks[star_j].value == "*":
                    star_j += 1
                d_name, j = _read_braced_name(toks, star_j)
                f_name, j = _read_braced_name(toks, j)
                if d_name is None or f_name is None or _render_time(d_name + f_name):
                    out.append(t)
                    i += 1
                    continue
                base = (path.parent if _IMPORT_CMDS[t.value] else root) / d_name
                child = resolve_tex(base, base, f_name)
                splice_child(child, t, f"{d_name}{f_name}", out)
                i = j
                continue
            if t.kind == CMD and t.value == "usepackage":
                name, j = _read_braced_name(toks, _skip_opt(toks, i + 1))
                out.append(t)
                for part in (name or "").split(","):
                    sty = root / (part.strip() + ".sty")
                    if part.strip() and sty.is_file() and sty not in stack:
                        out.extend(toks[i + 1:j])
                        out.extend(splice(sty))
                        i = j
                        break
                else:
                    i += 1
                continue
            if t.kind == CMD and t.value in ("input", "include", "includeonly", "subfile"):
                name, j = _read_braced_name(toks, i + 1)
                if name is None or (t.value != "includeonly" and _render_time(name)):
                    out.append(t)
                    i += 1
                    continue
                if t.value == "includeonly":
                    includeonly = {n.strip().removesuffix(".tex") for n in name.split(",") if n.strip()}
                    i = j
                    continue
                if (t.value == "include" and includeonly is not None
                        and name.removesuffix(".tex") not in includeonly):
                    i = j
                    continue
                child = resolve_tex(root, path.parent, name, search)
                if t.value == "include":
                    out.append(Token(CMD, "clearpage", "", r, t.line))
                splice_child(child, t, name, out)
                i = j
                continue
            out.append(t)
            i += 1
        stack.pop()
        return out

    def splice_child(child: Path | None, t: Token, name: str, out: list[Token]) -> None:
        r = t.file
        if child is None:
            loaded.warnings.append({"file": r, "line": t.line,
                                    "message": f"\\{t.value}{{{name}}}: file not found, skipped"})
        elif any(fnmatch.fnmatch(rel(child), g) for g in exclude):
            return
        elif child in stack:
            loaded.warnings.append({"file": r, "line": t.line,
                                    "message": f"\\{t.value}{{{name}}}: recursive include skipped"})
        else:
            out.extend(splice(child))

    loaded.tokens = splice(main)
    # bibliography / style files referenced from the source also count for staleness
    for t_i, t in enumerate(loaded.tokens):
        if t.kind == CMD and t.value in _DEP_SUFFIX:
            name, _ = _read_braced_name(loaded.tokens, _skip_opt(loaded.tokens, t_i + 1))
            if not name:
                continue
            for part in name.split(","):
                part = part.strip()
                suffix = _DEP_SUFFIX[t.value]
                for cand in (root / part, root / (part + suffix)):
                    if cand.is_file() and rel(cand) not in loaded.files:
                        loaded.files.append(rel(cand))
                        break
    return loaded


def _skip_opt(tokens: list[Token], i: int) -> int:
    while i < len(tokens) and tokens[i].kind == WS:
        i += 1
    if i < len(tokens) and tokens[i].is_char("["):
        depth = 0
        while i < len(tokens):
            if tokens[i].is_char("["):
                depth += 1
            elif tokens[i].is_char("]"):
                depth -= 1
                if depth == 0:
                    return i + 1
            i += 1
    return i


def source_mtimes(root: Path, files: list[str]) -> list[dict]:
    out = []
    for f in files:
        p = root / f
        try:
            out.append({"path": f, "mtime": p.stat().st_mtime})
        except OSError:
            out.append({"path": f, "mtime": 0.0})
    return out
