"""Pipeline: load -> declarations -> tree -> walk -> resolve -> prerender -> files."""
from __future__ import annotations

import html as _html
import json
import logging
import re
import shutil
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from . import pdfsvg, tikz
from . import tree as T
from .bib import Bibliography
from .classes import CLASSES, apply_class_theorems
from .config import BookConfig, ConfigError, apply_config, load_config
from .loader import BookError, Loaded, load, source_mtimes
from .model import PH_OPEN
from .prerender import Typeset, client_html, copy_fonts, fill, typeset
from .preamble import Declarations, scan
from .tokenizer import tokenize
from .references import find_cycles, finalize
from .render import Ctx, Walker

log = logging.getLogger(__name__)

FORMAT_VERSION = 2   # bump when the output format changes on purpose


def _code_hash() -> str:
    """Hash of the parser + prerender sources: any code change invalidates cached parses."""
    import hashlib
    h = hashlib.sha256()
    here = Path(__file__).resolve().parent
    pre = here.parent / "prerender"
    for f in sorted(here.glob("*.py")) + sorted(pre.glob("*.mjs")) + sorted(pre.glob("*.py")):
        h.update(f.name.encode())
        h.update(f.read_bytes())
    return h.hexdigest()[:12]


PARSER_VERSION = f"{FORMAT_VERSION}+{_code_hash()}"
SVG_LIMIT = 15 * 1024 * 1024
_TAG_RE = re.compile(r"<[^>]+>")


@dataclass
class Parsed:
    graph: dict
    book_html: str
    report: dict
    css: str
    meta: dict
    output: str
    images: list[str] = field(default_factory=list)
    generated: dict[str, bytes] = field(default_factory=dict)   # assets/<rel> written by write_outputs
    root: Path | None = None
    label_numbers: dict[str, str] = field(default_factory=dict)   # label -> printed number
    label_types: dict[str, str] = field(default_factory=dict)     # label -> cleveref type
    timings: dict[str, float] = field(default_factory=dict)


def plain(s: str) -> str:
    return re.sub(r"\s+", " ", _html.unescape(_TAG_RE.sub("", s))).strip()


def _book_root(target: Path) -> Path:
    target = Path(target).expanduser().resolve()
    return target.parent if target.is_file() else target


def _declarations(loaded: Loaded, cfg: BookConfig, warnings: list[dict]) -> Declarations:
    """Scan the book (plus texgraph.toml macro_files), add class-provided theorem environments,
    then apply the config overrides."""
    root = loaded.root
    extra = []
    for name in cfg.macro_files:
        p = root / name
        if not p.is_file():
            warnings.append({"file": str(cfg.path or ""), "line": 0,
                             "message": f"macro_files: {name} not found"})
            continue
        extra += tokenize(p.read_text(encoding="utf-8", errors="replace"), name,
                          at_letter=p.suffix in (".sty", ".cls"))
        if name not in loaded.files:
            loaded.files.append(name)
    decl = scan(extra + loaded.tokens)
    local_cls = root / f"{decl.doc_class}.cls"
    if decl.doc_class not in CLASSES and local_cls.is_file():
        # an unknown local class: take its theorem declarations (not its macros)
        cls_decl = scan(tokenize(local_cls.read_text(encoding="utf-8", errors="replace"),
                                 local_cls.name, at_letter=True))
        for env, tt in cls_decl.theorems.items():
            if env not in decl.theorems:
                decl.theorems[env] = tt
                if env in cls_decl.own_counters:
                    decl.own_counters.setdefault(env, cls_decl.own_counters[env])
    apply_class_theorems(decl)
    apply_config(decl, cfg)
    if not decl.has_document:
        warnings.append({"file": loaded.files[0] if loaded.files else "", "line": 1,
                         "message": "no \\begin{document}: the whole file is rendered as the body"})
    return decl


def _external_labels(root: Path, loaded: Loaded, decl: Declarations, walker: Walker,
                     warnings: list[dict]) -> None:
    """xr's \\externaldocument[prefix]{doc}: when doc.tex sits in the book, parse it (labels only) and
    add its labels under the prefix, so `\\ref{prefix-x}` prints the other document's number."""
    from .model import Label
    for prefix, name in decl.external_docs:
        path = root / (name if name.endswith(".tex") else name + ".tex")
        if not path.is_file() or path.resolve() == loaded.main.resolve():
            warnings.append({"file": loaded.files[0] if loaded.files else "", "line": 0,
                             "message": f"\\externaldocument{{{name}}}: {path.name} not found in the book; "
                                        f"refs to {prefix}* stay unresolved"})
            continue
        ext = parse_book(path, output="none", _external=False)
        for lab, num in ext.label_numbers.items():
            walker.labels.setdefault(prefix + lab, Label(prefix + lab, "external", ext.label_types.get(lab, ""),
                                                         num, None, "", path.name, 0))
        loaded.files += [f["path"] for f in ext.meta["source_files"] if f["path"] not in loaded.files]


def parse_book(target: Path, output: str = "chtml", config: Path | None = None,
               asset_cache: Path | None = None, _external: bool = True) -> Parsed:
    """output: chtml (default) | svg | client (no pre-render: MathJax runs in the browser) |
    auto (svg unless book.html would exceed ~15 MB) | none (math left as TeX source).
    config: explicit texgraph.toml (default: search the book dir, then $TEXGRAPH_HOME/<book>/).
    asset_cache: where PDF figures converted to SVG are kept by content hash (default: not kept)."""
    t0 = time.perf_counter()
    target = Path(target)
    root = _book_root(target)
    if not root.is_dir():
        raise BookError(f"{target} is neither a directory nor a .tex file")
    cfg = load_config(root, config)
    main = None
    if cfg.main and not Path(target).expanduser().resolve().is_file():
        main = root / cfg.main
        if not main.is_file():
            raise ConfigError(f"{cfg.path}: main: {cfg.main} not found in {root}")
    loaded: Loaded = load(root if main is not None else target, main=main, exclude=cfg.exclude)
    if cfg.path is not None:
        try:
            cfg_rel = str(cfg.path.resolve().relative_to(loaded.root))
        except ValueError:
            cfg_rel = str(cfg.path.resolve())
        loaded.files.append(cfg_rel)
    warnings: list[dict] = list(loaded.warnings)
    decl = _declarations(loaded, cfg, warnings)
    warnings += decl.warnings
    from .render import KNOWN_ENVS, OPAQUE_ENVS

    def result_level(name: str) -> bool:
        return name == "proof" or name in decl.theorems

    def closable(name: str) -> bool:
        known = (name in KNOWN_ENVS or name in OPAQUE_ENVS or name in decl.user_envs
                 or name in T.MATH_ENVS)
        return result_level(name) or name in decl.callouts or not known

    nodes = T.build(loaded.tokens, warnings, closable=closable, result_level=result_level)
    walker = Walker(decl, loaded.root)
    walker.bib = Bibliography.load(loaded.root, decl.bib_files, loaded.tokens, loaded.main)
    bbl = loaded.main.with_suffix(".bbl")
    if walker.bib.entries and bbl.is_file() and bbl.name not in loaded.files:
        loaded.files.append(bbl.name)
    walker.tikz_enabled = cfg.tikz_enabled and tikz.tools_available()
    body_html = walker.render_document(nodes)
    tikz_html, tikz_warnings = tikz.render_all(walker.tikz_items, decl)
    fig_html, generated, fig_warnings = pdfsvg.render_all(loaded.root, walker.pdf_figures, asset_cache)
    warnings += walker.warnings + walker.bib.warnings + tikz_warnings + fig_warnings
    if _external and decl.external_docs:
        _external_labels(loaded.root, loaded, decl, walker, warnings)
    loaded.files += [f for f in walker.extra_files if f not in loaded.files]
    rs = finalize(walker.results, walker.labels, walker.refs, walker.proofs, decl)
    warnings += rs.warnings + decl.macros.warnings
    t1 = time.perf_counter()

    # math TeX with in-math refs resolved to \href
    for item in walker.math:
        if PH_OPEN in item.tex:
            item.tex = fill(item.tex, {"Q": rs.ref_tex})
    macros = decl.macros.mathjax_macros()
    base_table = {"R": rs.ref_html, "P": rs.proof_for, "Q": rs.ref_tex, "B": [walker.bibliography_html()],
                  "T": tikz_html, "G": fig_html}

    def assemble(ts: Typeset) -> str:
        return fill(body_html, {**base_table, "M": ts.html})

    if output == "none":
        from .prerender import _fallback
        ts = Typeset(_fallback(walker.math), "", "none")
    elif output == "client":
        ts = Typeset(client_html(walker.math), "", "client")
    else:
        ts = typeset(walker.math, macros, "chtml" if output == "chtml" else "svg")
    book_html = assemble(ts)
    if output == "auto" and ts.output == "svg" and len(book_html.encode()) > SVG_LIMIT:
        log.info("SVG book.html is %.1f MB; switching to CHTML", len(book_html.encode()) / 2**20)
        ts = typeset(walker.math, macros, "chtml")
        book_html = assemble(ts)
    warnings += ts.warnings
    t2 = time.perf_counter()

    # node fragments keep math as TeX (span.math, typeset by the browser): a second pre-rendered copy of
    # every statement and proof made graph.json as big as book.html
    fragments_math = "none" if ts.output == "none" else "client"
    table = {**base_table, "M": ts.html if fragments_math == "none" else client_html(walker.math)}
    raw_table = {**base_table, "M": [m.raw for m in walker.math]}
    book_title = plain(fill(walker.inline(T.build(decl.title), Ctx()), raw_table)) if decl.title else ""

    root = loaded.root
    parsed_at = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    src_files = source_mtimes(root, loaded.files)
    types = {name: {"display": tt.display, "abbrev": tt.abbrev, "counter": tt.counter,
                    "numbered": True}
             for name, tt in decl.theorems.items()
             if tt.is_node and any(r.type == name for r in walker.results)}
    node_list = []
    for r in walker.results:
        proof_tex = "\n\n".join(r.proof_tex) if r.proof_tex else None
        proof_html = "".join(fill(h, table) for h in r.proof_html) if r.proof_html else None
        node_list.append({
            "id": r.id, "type": r.type, "number": r.number,
            "name_tex": r.name_tex,
            "name_html": fill(r.name_html, table),
            "name_text": plain(fill(r.name_html, raw_table)),
            "statement_tex": r.statement_tex,
            "statement_html": fill(r.statement_html, table),
            "proof_tex": proof_tex, "proof_html": proof_html,
            "labels": r.labels, "unlabeled": r.unlabeled,
            "location": {"file": r.file, "line": r.line, "chapter": r.chapter, "section": r.section,
                         "section_title": plain(fill(r.section_title_html, raw_table)),
                         "anchor": r.id},
        })
    graph = {
        "schema_version": 1,
        "book": {"name": root.name, "path": str(root), "main_file": str(loaded.main.relative_to(root)),
                 "title": book_title, "parsed_at": parsed_at, "source_files": src_files,
                 "math_output": ts.output, "types": types},
        "nodes": node_list,
        "edges": rs.edges,
    }
    pct = round(100.0 * rs.refs_to_nodes / rs.refs_total, 1) if rs.refs_total else 100.0
    report = {
        "counts": {"nodes": len(node_list), "edges": len(rs.edges), "refs_total": rs.refs_total,
                   "refs_to_nodes": rs.refs_to_nodes, "refs_resolved_pct": pct},
        "unresolved_refs": rs.unresolved,
        "unlabeled_results": [{"id": r.id, "type": r.type, "file": r.file, "line": r.line}
                              for r in walker.results if r.unlabeled],
        "non_result_refs": rs.non_result,
        "self_refs_dropped": rs.self_refs,
        "cycles": find_cycles([r.id for r in walker.results], rs.edges),
        "warnings": warnings,
        "math_output": ts.output,
        "config_used": cfg.as_report(),
    }
    if fragments_math == "client":
        graph["book"]["macros"] = decl.macros.client_macros()
        graph["book"]["fragments_math"] = "client"
    meta = {"parser_version": PARSER_VERSION, "book": root.name, "path": str(root),
            "main_file": graph["book"]["main_file"], "parsed_at": parsed_at,
            "source_files": src_files, "math_output": ts.output}
    t3 = time.perf_counter()
    timings = {"parse": round(t1 - t0, 3), "prerender": round(t2 - t1, 3),
               "assemble": round(t3 - t2, 3), "total": round(t3 - t0, 3)}
    label_numbers = {name: lab.number for name, lab in walker.labels.items() if lab.kind != "external"}
    label_types = {name: lab.ref_type for name, lab in walker.labels.items() if lab.kind != "external"}
    return Parsed(graph=graph, book_html=book_html, report=report, css=ts.css, meta=meta,
                  output=ts.output, images=walker.images, generated=generated, root=root, timings=timings,
                  label_numbers=label_numbers, label_types=label_types)


def write_outputs(p: Parsed, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "graph.json").write_text(json.dumps(p.graph, ensure_ascii=False), encoding="utf-8")
    (out_dir / "book.html").write_text(p.book_html, encoding="utf-8")
    (out_dir / "report.json").write_text(json.dumps(p.report, ensure_ascii=False, indent=1),
                                         encoding="utf-8")
    (out_dir / "mathjax.css").write_text(p.css, encoding="utf-8")
    if p.output == "chtml":
        copy_fonts(out_dir / "fonts")
    if p.images and p.root is not None:
        for rel in p.images:
            dest = out_dir / "assets" / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p.root / rel, dest)
    for rel, data in p.generated.items():
        dest = out_dir / "assets" / rel
        if not (dest.is_file() and dest.stat().st_size == len(data)):
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
    # meta.json last: its presence marks a complete parse
    (out_dir / "meta.json").write_text(json.dumps(p.meta, indent=1), encoding="utf-8")
