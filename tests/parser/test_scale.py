import random
import time

from conftest import nodes_by_id


def test_large_synthetic_book(parse):
    rnd = random.Random(7)
    parts = []
    for ch in range(1, 7):
        parts.append(f"\\chapter{{C{ch}}}")
        for k in range(100):
            i = (ch - 1) * 100 + k
            deps = ",".join(f"thm:{rnd.randrange(i)}" for _ in range(min(i, 3)))
            ref = f"By \\cref{{{deps}}} and $\\int_0^{{{k}}} f\\,d\\mu$." if deps else "Base."
            parts.append(f"\\begin{{theorem}}\\label{{thm:{i}}} $x_{{{i}}}$ \\end{{theorem}}\n"
                         f"\\begin{{proof}} {ref} \\end{{proof}}")
    t = time.perf_counter()
    p = parse("\n".join(parts))
    elapsed = time.perf_counter() - t
    n = nodes_by_id(p)
    assert len(n) == 600 and n["thm:599"]["number"] == "6.100"
    assert p.report["counts"]["edges"] > 1000 and p.report["unresolved_refs"] == []
    assert elapsed < 10
