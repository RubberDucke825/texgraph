"""texgraph.toml: search order, validation, and every override kind (CONTRACT 10)."""
import pytest

from conftest import PREAMBLE, make_book, nodes_by_id, text_of
from texgraph.parser import parse_book
from texgraph.parser.config import ConfigError, load_config, parse_config

BODY = r"""
\chapter{A}
\begin{theorem}\label{thm:a} A \end{theorem}
\begin{remark} R \end{remark}
\begin{claim}\label{c} By \cref{thm:a}. \end{claim}
\begin{note} Note body cites \cref{thm:a}. \end{note}
"""
PRE = PREAMBLE + r"\newtheorem{claim}[theorem]{Claim}" + "\n" + r"\newenvironment{note}{}{}"


def test_search_order_book_dir_then_home_then_explicit(tmp_path, monkeypatch):
    home = tmp_path / "home"
    monkeypatch.setenv("TEXGRAPH_HOME", str(home))
    book = make_book(tmp_path / "mybook", BODY, PRE)
    assert load_config(book).path is None
    (home / "mybook").mkdir(parents=True)
    (home / "mybook" / "config.toml").write_text('ignore_envs = ["x"]\n')
    assert load_config(book).ignore_envs == ["x"]
    (book / "texgraph.toml").write_text('ignore_envs = ["y"]\n')
    assert load_config(book).ignore_envs == ["y"]                   # book dir wins
    explicit = tmp_path / "other.toml"
    explicit.write_text('ignore_envs = ["z"]\n')
    assert load_config(book, explicit).ignore_envs == ["z"]         # explicit replaces the search
    with pytest.raises(ConfigError, match="not found"):
        load_config(book, tmp_path / "missing.toml")


@pytest.mark.parametrize("data, key", [
    ({"mian": "x.tex"}, "mian"),
    ({"exclude": "a"}, "exclude"),
    ({"types": {"claim": {"numbered": "yes"}}}, "types.claim.numbered"),
    ({"types": {"claim": {"colour": "red"}}}, "types.claim.colour"),
    ({"callouts": {"x": 1}}, "callouts"),
    ({"tikz": {"enabled": 1}}, "tikz.enabled"),
])
def test_validation_names_the_key(data, key):
    with pytest.raises(ConfigError, match=key.replace(".", r"\.")):
        parse_config(data)


def test_invalid_toml_is_a_clear_error(tmp_path):
    book = make_book(tmp_path / "b", BODY, PRE)
    (book / "texgraph.toml").write_text("types = [\n")
    with pytest.raises(ConfigError, match="invalid TOML"):
        parse_book(book, output="none")


def test_overrides_apply_and_are_reported(tmp_path):
    book = make_book(tmp_path / "b", BODY, PRE)
    (book / "texgraph.toml").write_text("""
ref_commands = ["uses"]
[types.claim]
abbrev = "Clm"
numbered = false
[types.remark]
numbered = true
counter = "theorem"
style = "plain"
[callouts]
note = "N.B."
""")
    p = parse_book(book, output="none")
    n = nodes_by_id(p)
    assert set(n) == {"thm:a", "remark-1.2"}          # claim unnumbered -> not a node; remark promoted
    assert p.graph["book"]["types"]["remark"]["counter"] == "theorem"
    assert "N.B." in text_of(p.book_html) and 'class="callout callout-note"' in p.book_html
    used = p.report["config_used"]
    assert used["path"].endswith("texgraph.toml") and used["types"]["claim"] == {"abbrev": "Clm", "numbered": False}
    assert "texgraph.toml" in [f["path"] for f in p.graph["book"]["source_files"]]   # edits trigger a re-parse


def test_explicit_config_argument_and_main(tmp_path):
    book = tmp_path / "b"
    book.mkdir()
    for name in ("one.tex", "two.tex"):
        (book / name).write_text("\\documentclass{article}\\usepackage{amsthm}\\newtheorem{theorem}{Theorem}"
                                 f"\\begin{{document}}\\begin{{theorem}}\\label{{{name[:3]}}}x\\end{{theorem}}"
                                 "\\end{document}")
    cfg = tmp_path / "cfg.toml"
    cfg.write_text('main = "two.tex"\n')
    p = parse_book(book, output="none", config=cfg)
    assert p.graph["book"]["main_file"] == "two.tex" and set(nodes_by_id(p)) == {"two"}
    cfg.write_text('main = "nope.tex"\n')
    with pytest.raises(ConfigError, match="nope.tex"):
        parse_book(book, output="none", config=cfg)

