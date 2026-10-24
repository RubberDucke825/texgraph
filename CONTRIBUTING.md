# Contributing to texgraph

Thanks for helping. Bug reports with a minimal `.tex` file are the most useful contribution:
most parser fixes start as a new corpus case.

## Development setup

You need Python 3.13+, [uv](https://docs.astral.sh/uv/), and Node 22+.

```sh
git clone https://github.com/RubberDucke825/texgraph
cd texgraph
uv sync                                   # Python env with pytest and jsonschema
(cd frontend && npm install && npm run build)
(cd e2e && npm install && npx playwright install chromium)
python tests/corpus/stacks/fetch.py       # optional: the Stacks Project corpus (see below)
```

`npm run build` writes the app into `texgraph/_static/` and the MathJax prerender bundle into
`texgraph/prerender/`. Both are committed, so a plain `pip install` or `uv tool install` works
without Node tooling. If you change anything under `frontend/`, run the build and commit its
output; CI fails when the committed build is stale.

Run the app on the bundled sample book:

```sh
uv run texgraph demo                      # or: uv run texgraph serve examples/sample-book
cd frontend && npm run dev                # Vite dev server with the mock data in frontend/public/data
```

## Tests

```sh
uv run pytest tests/parser tests/acceptance   # parser unit tests + black-box CLI tests on the corpus
cd frontend && npm run typecheck
```

End-to-end tests run Playwright against a running server; see `e2e/README.md` for the
environment variables that point the library and client-math specs at extra servers.

```sh
uv run texgraph serve examples/sample-book --no-open --port 9000     # terminal 1
cd e2e && BASE_URL=http://127.0.0.1:9000 npx playwright test         # terminal 2
```

Some tests run against a private book that is not in the repository. They read its path
from `TEXGRAPH_QUANTBOOK` and skip when it is unset; CI never sets it.

## Where things live

| Path | What |
|---|---|
| `texgraph/parser/` | LaTeX reader: preamble declarations, macros, numbering, references, HTML rendering |
| `texgraph/cli.py`, `texgraph/server.py`, `texgraph/cache.py` | CLI, local HTTP server, parse cache in `~/.texgraph/` |
| `frontend/src/` | React app: reader, DAG panel, library page, client-side MathJax |
| `frontend/design/` | design hand-off: stylesheets and static mockups |
| `schema/graph.schema.json` | schema of `graph.json` |
| `tests/parser/` | parser unit tests (import `texgraph`) |
| `tests/acceptance/` | black-box tests through the CLI only |
| `tests/corpus/` | small standalone books plus `expected.json` each |
| `e2e/` | Playwright browser tests |
| `examples/sample-book/` | the demo book |
| `docs/` | data contract and design decisions |

## Adding a corpus case

1. Create `tests/corpus/<case>/main.tex`, the smallest book that shows the behaviour. Put extra
   files (`\input` targets, `.sty`, `texgraph.toml`) next to it.
2. Write `tests/corpus/<case>/expected.json`. The keys are documented in `tests/corpus/README.md`;
   list only what the case is about, and say why in `"notes"`.
3. If the book compiles, check its numbers against LaTeX with
   `python3 -I tests/corpus/verify_numbers.py <case>` (needs `tectonic`). Otherwise set `"verify": false`.
4. Add a row to the table in `tests/corpus/README.md`.
5. Run `uv run pytest tests/acceptance -k <case>`.

Only add text you are allowed to redistribute. Third-party material goes in through a
`fetch.py` that downloads a pinned version and checks its hash, like `tests/corpus/stacks/`.

## Before you push: the public-tree check

```sh
sh tools/check_public.sh
```

It scans every tracked and untracked, non-ignored file for home-directory paths, personal
e-mail addresses, and private book names, and fails with `file:line` for each hit. CI runs it
too. To also catch your own name or e-mail, put one regular expression per line in
`.git/info/private-patterns`; that file stays inside `.git` and is never pushed. The script
also warns when the identity of your next commit matches one of those patterns.

No hooks are installed for you. To run the check automatically before every push, add a hook
yourself:

```sh
printf '#!/bin/sh\nexec sh tools/check_public.sh\n' > .git/hooks/pre-push
chmod +x .git/hooks/pre-push
```

## Pull requests

Keep changes focused, describe how you tested them, and add a corpus case or unit test for any
parser change. CI (`.github/workflows/ci.yml`) must be green.
