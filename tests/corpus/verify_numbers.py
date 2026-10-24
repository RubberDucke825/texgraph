"""Cross-check every case's expected "numbers" against what LaTeX itself prints.

    python3 tests/corpus/verify_numbers.py [case ...]

Copies each case to a temporary directory, compiles it there with tectonic
(never inside the repo), reads \\newlabel entries from the .aux files and compares
them with expected.json["numbers"]. Generated ids of unlabeled results (such as
"theorem-1.3") have no \newlabel and are skipped. Cases with "verify": false
(the deliberately broken one) and stacks/ are skipped.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
NEWLABEL = re.compile(r"\\newlabel\{([^}@]+)\}\{\{([^{}]*)\}")


def aux_numbers(build: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    for aux in build.rglob("*.aux"):
        for m in NEWLABEL.finditer(aux.read_text(encoding="utf-8", errors="replace")):
            out[m.group(1)] = m.group(2)
    return out


def verify(case: Path) -> list[str]:
    exp = json.loads((case / "expected.json").read_text())
    if exp.get("verify") is False or "numbers" not in exp:
        return []
    with tempfile.TemporaryDirectory(prefix=f"texgraph-verify-{case.name}-") as tmp:
        work = Path(tmp) / case.name
        shutil.copytree(case, work)
        for stub in exp.get("verify_stub_files", []):
            (work / stub).write_text("% stub created by verify_numbers.py\n")
        main = exp.get("main_file", "main.tex")
        r = subprocess.run(["tectonic", "--keep-intermediates", "--keep-logs", main],
                           cwd=work, capture_output=True, text=True)
        if r.returncode != 0:
            return [f"tectonic failed:\n{r.stderr[-2000:]}"]
        nums = aux_numbers(work)
    problems = []
    for lab, want in exp.get("equation_numbers", {}).items():
        if f"({nums.get(lab)})" != want:
            problems.append(f"{lab}: expected {want!r}, LaTeX says ({nums.get(lab)})")
    for lab, want in exp["numbers"].items():
        if re.fullmatch(r"[a-z]+-[\d.]+", lab):   # generated id of an unlabeled result
            continue
        got = nums.get(lab)
        if got != want:
            problems.append(f"{lab}: expected {want!r}, LaTeX says {got!r}")
    return problems


def main(argv: list[str]) -> int:
    cases = [HERE / a for a in argv] or sorted(p.parent for p in HERE.glob("*/expected.json"))
    bad = 0
    for case in cases:
        if case.name == "stacks":
            continue
        problems = verify(case)
        status = "OK" if not problems else "MISMATCH"
        print(f"{case.name:24s} {status}")
        for p in problems:
            print("   ", p)
        bad += bool(problems)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
