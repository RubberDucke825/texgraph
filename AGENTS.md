# texgraph

Reads a LaTeX math book as a web page and shows what every theorem depends on. Dependencies come only from explicit `\ref`-style commands. A Python package (`texgraph/`, parser, CLI and server) with a React and Vite reader (`frontend/`). The repo is public.

`CONTRIBUTING.md` has the full setup and the steps for adding a corpus case. `docs/CONTRACT.md` and `docs/DECISIONS.md` record the data contract and past decisions.

## Commands

| Command | What it does |
|---|---|
| `uv sync` | Python dependencies |
| `uv run pytest tests/parser tests/acceptance` | The full Python suite. A bare `pytest` runs only `tests/parser` |
| `uv run pytest tests/acceptance -k <case>` | One corpus case |
| `cd frontend && npm run typecheck` | Frontend type check |
| `cd frontend && npm run build` | Builds the reader into `texgraph/_static/` and `texgraph/prerender/` |
| `uv run texgraph serve examples/sample-book --no-open --port 9000` | Server for the sample book |
| `cd e2e && BASE_URL=http://127.0.0.1:9000 npx playwright test` | Browser tests against that server |
| `sh tools/check_public.sh` | Fails if a file that would be published holds a private string |

Use `uv run python -m pytest` if `.venv/bin/pytest` complains about its interpreter path.

## Conventions

- `texgraph/_static/` and `texgraph/prerender/` are committed build output. After any change under `frontend/`, run the build and commit its output with the change; CI fails on a stale build. Don't edit those folders by hand.
- A parser change comes with a unit test or a corpus case. Corpus text must be redistributable; third-party material comes only through a hashed `fetch.py`.
- Tests against the private book read its path from `TEXGRAPH_QUANTBOOK` and skip when it is unset. CI never sets it.
- Ports 9000 (server) and 9001 (Vite, strict) are this project's.

## Hard rules

| Rule | Why |
|---|---|
| Run `sh tools/check_public.sh` before every commit you intend to be pushed, and keep home-directory paths, personal e-mail addresses and the private book's name out of tracked files, this one included | The repo is public and history can't be recalled |
| Treat the private book folder and `tasks/` as read-only inputs that never get committed | They are private working material, kept out by ignore rules that a forced add would bypass |
| Don't push to `main` or create a `v*` tag unless I ask | A push to `main` publishes the Pages demo and a tag cuts a release |
