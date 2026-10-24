#!/bin/sh
# Regenerate the Vite dev mock (frontend/public/data) from a book's real parser output.
# usage: tools/refresh_mock.sh [BOOK] [texgraph parse options...]
#   BOOK defaults to examples/sample-book. The mock is committed and public: only use books whose
#   text may be published.
set -e
cd "$(dirname "$0")/.."
BOOK=examples/sample-book
case "$1" in
  ""|-*) ;;
  *) BOOK="$1"; shift ;;
esac
OUT=frontend/public/data
rm -rf "$OUT"
uv run texgraph parse "$BOOK" --force --out "$OUT" "$@"
rm -f "$OUT/meta.json"
# the mock is committed: replace the absolute book path (it contains the local home dir)
uv run python - "$OUT/graph.json" "$BOOK" <<'PY'
import json, sys
p, book = sys.argv[1], sys.argv[2]
g = json.load(open(p, encoding="utf-8"))
g["book"]["path"] = book
open(p, "w", encoding="utf-8").write(json.dumps(g, ensure_ascii=False))
PY
echo "$OUT refreshed from $BOOK"
