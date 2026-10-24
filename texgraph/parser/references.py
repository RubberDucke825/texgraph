"""Resolve refs after the walk: cleveref text, proof owners, node labels, edges, report data."""
from __future__ import annotations

from dataclasses import dataclass, field

from .model import Label, Proof, Ref, Result
from .preamble import Declarations
from .render import attr, esc

SECTION_TYPES = {"section", "subsection", "subsubsection"}
DEFAULT_NAMES = {
    "equation": ("Equation", "Equations"), "section": ("Section", "Sections"),
    "chapter": ("Chapter", "Chapters"), "appendix": ("Appendix", "Appendices"),
    "part": ("Part", "Parts"), "paragraph": ("Paragraph", "Paragraphs"),
    "subparagraph": ("Paragraph", "Paragraphs"), "item": ("Item", "Items"),
    "footnote": ("Footnote", "Footnotes"), "figure": ("Figure", "Figures"),
    "table": ("Table", "Tables"), "page": ("Page", "Pages"),
}
ABBREVIATED = {"equation": ("Eq.", "Eqs."), "figure": ("Fig.", "Figs.")}


def plural(word: str) -> str:
    if word.endswith("y") and len(word) > 1 and word[-2].lower() not in "aeiou":
        return word[:-1] + "ies"
    if word.endswith(("s", "x", "ch", "sh")):
        return word + "es"
    return word + "s"


@dataclass
class Resolved:
    edges: list[dict] = field(default_factory=list)
    unresolved: list[dict] = field(default_factory=list)
    non_result: list[dict] = field(default_factory=list)
    self_refs: list[dict] = field(default_factory=list)
    refs_total: int = 0
    refs_to_nodes: int = 0
    ref_html: dict[int, str] = field(default_factory=dict)
    ref_tex: dict[int, str] = field(default_factory=dict)
    proof_for: dict[int, str] = field(default_factory=dict)
    warnings: list[dict] = field(default_factory=list)


class Namer:
    """cleveref names for a label's type, honouring capitalise / noabbrev / \\crefname."""

    def __init__(self, decl: Declarations):
        self.decl = decl

    def name(self, ref_type: str, cap: bool, many: bool) -> str:
        d = self.decl
        table = d.Crefnames if cap else d.crefnames
        if ref_type in table:
            return table[ref_type][1 if many else 0]
        if ref_type in d.theorems:
            sing = d.theorems[ref_type].display
            pair = (sing, plural(sing))
        else:
            base = "section" if ref_type in SECTION_TYPES else ref_type
            pair = DEFAULT_NAMES.get(base, (base.capitalize(), plural(base.capitalize())))
            if not cap and not d.cref_noabbrev and base in ABBREVIATED:
                pair = ABBREVIATED[base]
        word = pair[1 if many else 0]
        if not cap:
            word = word[:1].lower() + word[1:]
        return word


def _num(lab: Label) -> str:
    if lab.ref_type == "equation":
        return f"({lab.number})"
    return lab.number


def _kind(lab: Label | None) -> str:
    if lab is None:
        return "unresolved"
    return lab.kind if lab.kind in ("result", "equation", "section", "remark", "external") else "other"


def _join_list(items: list[str]) -> str:
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def ref_segments(ref: Ref, labels: dict[str, Label], namer: Namer) -> list[tuple[str, str | None]]:
    """Ref text as segments (text, label or None); label segments become links."""
    cmd = ref.cmd
    looked = [(lab, labels.get(lab)) for lab in ref.labels]
    cap = cmd[:1].isupper() or namer.decl.cref_capitalise or not namer.decl.cleveref_loaded
    if cmd == "hyperref":
        return [(ref.text_html or "", ref.labels[0] if ref.labels else None)]
    if any(rec is None for _, rec in looked) and cmd not in ("cref", "Cref", "labelcref", "vref", "Vref"):
        return [("??", ref.labels[0] if ref.labels else None)]
    if cmd == "ref" or cmd in ("pageref", "cpageref", "Cpageref"):
        rec = looked[0][1]
        return [(rec.number or "??", looked[0][0])]
    if cmd == "eqref":
        rec = looked[0][1]
        return [(f"({rec.number})", looked[0][0])]
    if cmd in ("nameref", "Nameref"):
        rec = looked[0][1]
        return [(rec.title_html or rec.number or "??", looked[0][0])]
    if cmd in ("namecref", "nameCref", "lcnamecref", "namecrefs", "nameCrefs", "lcnamecrefs"):
        lab, rec = looked[0]
        word_cap = cmd.startswith("nameC") or (namer.decl.cref_capitalise and not cmd.startswith("lc"))
        return [(namer.name(rec.ref_type, word_cap, cmd.endswith("s")), lab)]
    if cmd in ("autoref", "Autoref"):
        lab, rec = looked[0]
        nm = namer.name(rec.ref_type, True, False)
        num = rec.number
        return [(f"{nm} {num}" if num else nm, lab)]
    if cmd in ("crefrange", "Crefrange"):
        (la, ra), (lb, rb) = looked[0], looked[1]
        nm = namer.name(ra.ref_type, cap, True)
        return [(nm + " ", None), (_num(ra), la), (" to ", None), (_num(rb), lb)]
    # cref family: group consecutive labels of the same type
    groups: list[list[tuple[str, Label | None]]] = []
    for lab, rec in looked:
        key = rec.ref_type if rec else None
        if groups and key is not None and groups[-1][0][1] is not None and groups[-1][0][1].ref_type == key:
            groups[-1].append((lab, rec))
        else:
            groups.append([(lab, rec)])
    segs: list[tuple[str, str | None]] = []
    for gi, grp in enumerate(groups):
        if gi:
            segs.append((" and " if gi == len(groups) - 1 else ", ", None))
        lab0, rec0 = grp[0]
        if rec0 is None:
            segs.append(("??", lab0))
            continue
        if cmd == "labelcref":
            for k, (lab, rec) in enumerate(grp):
                if k:
                    segs.append((" and " if k == len(grp) - 1 else ", ", None))
                segs.append((_num(rec), lab))
            continue
        word_cap = cap if gi == 0 else (namer.decl.cref_capitalise or not namer.decl.cleveref_loaded)
        nm = namer.name(rec0.ref_type, word_cap, len(grp) > 1)
        if len(grp) == 1:
            num = _num(rec0)
            segs.append((f"{nm} {num}" if num else nm, lab0))
            continue
        segs.append((nm + " ", None))
        for k, (lab, rec) in enumerate(grp):
            if k:
                segs.append((" and " if k == len(grp) - 1 else ", ", None))
            segs.append((_num(rec), lab))
    return segs


def _link_attrs(lab: str, rec: Label | None) -> tuple[str, str, str]:
    node = rec.node if rec else None
    return (rec.anchor if rec else "", node.id if node else "", _kind(rec))


def render_ref_html(ref: Ref, labels: dict[str, Label], namer: Namer) -> str:
    out = []
    for text, lab in ref_segments(ref, labels, namer):
        if lab is None or ref.nested_in is not None:   # inside \hyperref text: the link is the hyperref's
            out.append(text if ref.cmd == "hyperref" else esc(text))
            continue
        rec = labels.get(lab)
        anchor, node_id, kind = _link_attrs(lab, rec)
        body = text if ref.cmd == "hyperref" else esc(text)
        if rec is None:
            out.append(f'<a class="xref xref-unresolved" data-label="{attr(lab)}" data-node-id="" '
                       f'data-kind="unresolved">{body}</a>')
        elif ref.star or rec.kind == "external":   # external: an xr label of another document
            out.append(f'<span class="xref-nolink">{body}</span>')
        else:
            out.append(f'<a class="xref" href="#{attr(anchor)}" data-label="{attr(lab)}" '
                       f'data-node-id="{attr(node_id)}" data-kind="{kind}">{body}</a>')
    return "".join(out)


def _tex_escape(s: str) -> str:
    return "".join("\\" + c if c in "#$%&_{}" else c for c in s)


def render_ref_tex(ref: Ref, labels: dict[str, Label], namer: Namer) -> str:
    parts = []
    for text, lab in ref_segments(ref, labels, namer):
        t = text if ref.cmd == "hyperref" else _tex_escape(text)
        rec = labels.get(lab) if lab else None
        if rec is None or ref.star or rec.kind == "external" or ref.nested_in is not None:
            parts.append(t)
        else:
            parts.append(f"\\href{{#{rec.anchor}}}{{{t}}}")
    body = "".join(parts)
    return body if ref.math_text_mode else f"\\text{{{body}}}"


def finalize(results: list[Result], labels: dict[str, Label], refs: list[Ref], proofs: list[Proof],
             decl: Declarations) -> Resolved:
    rs = Resolved()
    namer = Namer(decl)
    # 1. proof owners
    for pr in proofs:
        owner = pr.owner_hint
        if pr.explicit_label:
            rec = labels.get(pr.explicit_label)
            if rec is not None and rec.node is not None:
                owner = rec.node
        pr.owner = owner
        if owner is None:
            rs.warnings.append({"file": pr.file, "line": pr.line,
                                "message": "proof with no preceding result; rendered standalone"})
            rs.proof_for[pr.idx] = ""
        else:
            owner.proof_tex.append(pr.tex)
            owner.proof_html.append(pr.html)
            rs.proof_for[pr.idx] = owner.id
    # 2. labels per node, primary id first
    for res in results:
        res.labels = [res.id] if res.id in labels else []
    by_id = {r.id: r for r in results}
    for name, rec in labels.items():
        node = rec.node
        if node is not None and name != node.id and node.id in by_id:
            node.labels.append(name)
    # 3. refs -> edges and report entries
    edges: dict[tuple[str, str], dict] = {}
    for ref in refs:
        rs.ref_html[ref.idx] = render_ref_html(ref, labels, namer)
        rs.ref_tex[ref.idx] = render_ref_tex(ref, labels, namer)
        user = ref.node
        for lab in ref.labels:
            if lab == ref.nested_in:   # \hyperref[lab]{... \ref*{lab}}: one occurrence, the hyperref's
                continue
            rs.refs_total += 1
            rec = labels.get(lab)
            in_node = user.id if user is not None else None
            if rec is None:
                rs.unresolved.append({"label": lab, "file": ref.file, "line": ref.line,
                                      "context": ref.context, "in_node": in_node})
                continue
            dep = rec.node
            if dep is None:
                rs.non_result.append({"label": lab, "kind": _kind(rec), "file": ref.file,
                                      "line": ref.line, "in_node": in_node})
                continue
            rs.refs_to_nodes += 1
            if ref.context not in ("statement", "proof") or user is None:
                continue
            if dep is user:
                rs.self_refs.append({"node": user.id, "label": lab, "file": ref.file, "line": ref.line})
                continue
            e = edges.get((dep.id, user.id))
            if e is None:
                e = edges[(dep.id, user.id)] = {"from": dep.id, "to": user.id, "source": ref.context,
                                                "count": 0}
            if ref.context == "statement":
                e["source"] = "statement"
            e["count"] += 1
    rs.edges = list(edges.values())
    return rs


def find_cycles(node_ids: list[str], edges: list[dict]) -> list[list[str]]:
    """One cycle per back edge found by an iterative DFS, as [a, b, ..., a]."""
    adj: dict[str, list[str]] = {n: [] for n in node_ids}
    for e in edges:
        adj.setdefault(e["from"], []).append(e["to"])
    color: dict[str, int] = {n: 0 for n in adj}
    cycles: list[list[str]] = []
    for root in adj:
        if color[root]:
            continue
        stack: list[tuple[str, int]] = [(root, 0)]
        path: list[str] = [root]
        color[root] = 1
        while stack:
            node, k = stack[-1]
            nbrs = adj.get(node, [])
            if k < len(nbrs):
                stack[-1] = (node, k + 1)
                nxt = nbrs[k]
                if color.get(nxt, 0) == 0:
                    color[nxt] = 1
                    stack.append((nxt, 0))
                    path.append(nxt)
                elif color.get(nxt) == 1:
                    cycles.append(path[path.index(nxt):] + [nxt])
            else:
                color[node] = 2
                stack.pop()
                path.pop()
    return cycles
