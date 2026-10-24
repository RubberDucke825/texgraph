"""Download the Stacks Project corpus files at a pinned commit (see README.md).

    python tests/corpus/stacks/fetch.py          # writes preamble.tex, categories-body.tex, main.tex

The Stacks Project is GFDL-licensed, so its text is not committed to this repository.
Every download is checked against the SHA-256 recorded below before anything is written;
a mismatch aborts without touching the directory. Re-running is a no-op when the files
are already present and intact.
"""
from __future__ import annotations

import hashlib
import sys
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
COMMIT = "a04446e57ec1fbc252a871afcec7752fb2807b14"  # stacks/stacks-project master, 2026-07-28
RAW = f"https://raw.githubusercontent.com/stacks/stacks-project/{COMMIT}/"

# upstream file -> SHA-256 of the full upstream file
UPSTREAM = {
    "preamble.tex": "3191aa403474341b4ed60f48f8d88dce1d69a672507704a33b197d32d3842ec7",
    "categories.tex": "62f7611af4c3feebd041db4728b42c7112004cfbb9fa5ecb643c6f5d90db3f25",
}
# written file -> SHA-256 of what we write
OUTPUT = {
    "preamble.tex": "3191aa403474341b4ed60f48f8d88dce1d69a672507704a33b197d32d3842ec7",
    "categories-body.tex": "1e8e4431354741c5b2353b4f55c005a2e1341b4e68ac24a4ac6be7d1f73c1030",
    "main.tex": "0466aa19e3db81331722b116f34ee70ec72e035ccd1b606347d4550ef5a875e6",
}
BODY_LINES = (7, 9849)  # inclusive: the chapter body between \begin{document} and \input{chapters}

MAIN = r"""% Wrapper written for texgraph's test corpus (see README.md). preamble.tex is the
% upstream file unchanged; categories-body.tex is lines 7-9849 of upstream
% categories.tex (the body between \begin{document} and \input{chapters}).
\input{preamble}
\begin{document}
\input{categories-body}
\end{document}
"""


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def intact() -> bool:
    return all((HERE / f).is_file() and sha256((HERE / f).read_bytes()) == h for f, h in OUTPUT.items())


def download(name: str) -> bytes:
    with urllib.request.urlopen(RAW + name, timeout=60) as r:
        data = r.read()
    if sha256(data) != UPSTREAM[name]:
        sys.exit(f"SHA-256 mismatch for {RAW + name}: got {sha256(data)}, expected {UPSTREAM[name]}")
    return data


def main() -> int:
    if intact():
        print("stacks corpus already present")
        return 0
    preamble = download("preamble.tex")
    lines = download("categories.tex").splitlines(keepends=True)
    out = {
        "preamble.tex": preamble,
        "categories-body.tex": b"".join(lines[BODY_LINES[0] - 1:BODY_LINES[1]]),
        "main.tex": MAIN.encode(),
    }
    for name, data in out.items():
        if sha256(data) != OUTPUT[name]:
            sys.exit(f"SHA-256 mismatch for generated {name}: got {sha256(data)}, expected {OUTPUT[name]}")
    for name, data in out.items():
        (HERE / name).write_bytes(data)
    print(f"wrote {', '.join(out)} from stacks-project@{COMMIT[:7]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
