"""Serve a frontend build with /data/* synthesised from a corpus case's expected.json.

Lets stress.spec.ts run before the real parser exists (or to isolate UI performance):

    (cd ../frontend && npx vite build --outDir /tmp/texgraph-dist)
    python3 -I synthetic_server.py --dist /tmp/texgraph-dist --case ../tests/corpus/wide --port 9002
    WIDE_BASE_URL=http://127.0.0.1:9002 npx playwright test stress.spec.ts

The fabricated book.html has one <section class="result"> per node and plain text
statements (no math); graph.json has the case's exact nodes, numbers and edges.
"""
from __future__ import annotations

import argparse
import html
import json
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

TYPES = {"def": "definition", "lem": "lemma", "prop": "proposition", "thm": "theorem", "cor": "corollary"}
ABBR = {"definition": "Def", "lemma": "Lem", "proposition": "Prop", "theorem": "Thm", "corollary": "Cor"}


def synthesise(case: Path) -> dict[str, bytes]:
    exp = json.loads((case / "expected.json").read_text())
    nums = exp.get("numbers", {})
    nodes = []
    for i, nid in enumerate(exp["node_ids"]):
        t = TYPES.get(nid.split(":")[0], "theorem")
        text = f"Statement of {nid}."
        nodes.append({"id": nid, "type": t, "number": nums.get(nid, str(i + 1)), "name_tex": "", "name_html": "",
                      "name_text": "", "statement_tex": text,
                      "statement_html": f'<div class="statement"><p>{html.escape(text)}</p></div>',
                      "proof_tex": None, "proof_html": None, "labels": [nid], "unlabeled": False,
                      "location": {"file": "main.tex", "line": i + 1, "chapter": "", "section": "",
                                   "section_title": "", "anchor": nid}})
    nodes.sort(key=lambda n: [int(x) if x.isdigit() else x for x in n["number"].split(".")])
    edges = [{"from": f, "to": t, "source": s, "count": 1} for f, t, s in exp["edges"]]
    types = {t: {"display": t.capitalize(), "abbrev": ABBR[t], "counter": "theorem", "numbered": True}
             for t in {n["type"] for n in nodes}}
    graph = {"schema_version": 1, "book": {"name": case.name, "path": str(case), "main_file": "main.tex",
             "title": f"Synthetic {case.name}", "parsed_at": "", "source_files": [], "types": types},
             "nodes": nodes, "edges": edges}
    deps: dict[str, list[str]] = {}
    for e in edges:
        deps.setdefault(e["to"], []).append(e["from"])
    parts = ['<article class="book">', f'<h1 class="chapter" id="ch-1" data-number="1">Synthetic {case.name}</h1>']
    by_id = {n["id"]: n for n in nodes}
    for n in nodes:
        refs = ", ".join(f'<a class="xref" href="#{d}" data-label="{d}" data-node-id="{d}" data-kind="result">'
                         f'{types[by_id[d]["type"]]["display"]} {by_id[d]["number"]}</a>' for d in sorted(deps.get(n["id"], [])))
        parts.append(f'<section class="result result-{n["type"]}" id="{n["id"]}" data-node-id="{n["id"]}" '
                     f'data-type="{n["type"]}" data-number="{n["number"]}"><header class="result-header">'
                     f'<span class="result-kind">{types[n["type"]]["display"]}</span> '
                     f'<span class="result-number">{n["number"]}</span></header><div class="result-body">'
                     f'<p>Statement of {n["id"]}.</p></div></section>')
        if refs:
            parts.append(f'<div class="proof" data-for="{n["id"]}"><div class="proof-header">Proof.</div>'
                         f'<div class="proof-body"><p>Combine {refs}.</p><span class="qed">□</span></div></div>')
    parts.append("</article>")
    report = {"counts": {"nodes": len(nodes), "edges": len(edges), "refs_total": len(edges),
                         "refs_to_nodes": len(edges), "refs_resolved_pct": 100.0},
              "unresolved_refs": [], "unlabeled_results": [], "non_result_refs": [], "self_refs_dropped": [],
              "cycles": [], "warnings": [{"file": "synthetic", "line": 1, "message": "synthetic data, no math"}]}
    return {"graph.json": json.dumps(graph).encode(), "book.html": "\n".join(parts).encode(),
            "report.json": json.dumps(report).encode(), "mathjax.css": b""}


class Handler(SimpleHTTPRequestHandler):
    data: dict[str, bytes] = {}

    def do_GET(self):
        path = self.path.split("?")[0].split("#")[0]
        if path.startswith("/data/") and path[6:] in self.data:
            body = self.data[path[6:]]
            ctype = {"json": "application/json", "html": "text/html", "css": "text/css"}[path.rsplit(".", 1)[1]]
            self.send_response(200)
            self.send_header("Content-Type", f"{ctype}; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if path == "/api/status":
            body = json.dumps({"book": "synthetic", "parsed_at": "", "stale": False}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        super().do_GET()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dist", required=True, type=Path)
    ap.add_argument("--case", required=True, type=Path)
    ap.add_argument("--port", type=int, default=9002)
    a = ap.parse_args()
    Handler.data = synthesise(a.case.resolve())
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), partial(Handler, directory=str(a.dist.resolve())))
    print(f"serving {a.dist} + synthetic {a.case.name} on http://127.0.0.1:{a.port}", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
