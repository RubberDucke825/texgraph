# Demo site

The [live demo](https://rubberducke825.github.io/texgraph/) is a static export of three books:
the bundled sample book and Jiří Lebl's *Basic Analysis: Introduction to Real Analysis*, Volumes I and II
([jirka.org/ra](https://www.jirka.org/ra/), CC BY-SA 4.0 / CC BY-NC-SA 4.0).

`.github/workflows/pages.yml` builds it on every push to `main`:

1. fetch Lebl's sources at a pinned commit into `demo/_src/ra` (gitignored; nothing of the book is
   committed here);
2. `uv run texgraph export --manifest demo/site.toml --out site`;
3. upload `site/` to GitHub Pages.

Files:

| File | Role |
|---|---|
| `site.toml` | the manifest: site title, footer notice, the books (paths relative to this folder) |
| `notice.html` | attribution shown in the library footer (`api/site`) |
| `ra-vol1.toml`, `ra-vol2.toml` | book configs: both volumes live in one folder, so each names its main file |

Build it locally (figures need `pdftocairo` from poppler: `brew install poppler` or
`apt-get install poppler-utils`; without it they show as placeholders):

```sh
git init demo/_src/ra
git -C demo/_src/ra fetch --depth 1 https://github.com/jirilebl/ra e21ec524ca7d54f800c693b948020c188d21d01f
git -C demo/_src/ra checkout FETCH_HEAD
uv run texgraph export --manifest demo/site.toml --out site
python -m http.server --directory site 9080   # then open http://127.0.0.1:9080/
```

To bump the book, change the commit in `pages.yml`, in the commands above and in `notice.html`.
