"""Per-book override layer: `texgraph.toml`.

Searched in the book directory, then `$TEXGRAPH_HOME/<book>/config.toml` (default `~/.texgraph`);
an explicit path (`--config`) replaces the search. Declarations found in the book always apply;
the config adds to or overrides them (see CONTRACT 10).
"""
from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from .loader import BookError

FILENAME = "texgraph.toml"
TYPE_KEYS = {"display": str, "abbrev": str, "counter": str, "numbered": bool, "style": str}
TOP_KEYS = {"main", "exclude", "macro_files", "ref_commands", "types", "callouts", "ignore_envs", "tikz"}


class ConfigError(BookError):
    pass


@dataclass
class TypeOverride:
    display: str | None = None
    abbrev: str | None = None
    counter: str | None = None
    numbered: bool | None = None
    style: str | None = None


@dataclass
class BookConfig:
    path: Path | None = None
    main: str | None = None
    exclude: list[str] = field(default_factory=list)
    macro_files: list[str] = field(default_factory=list)
    ref_commands: list[str] = field(default_factory=list)
    types: dict[str, TypeOverride] = field(default_factory=dict)
    callouts: dict[str, str] = field(default_factory=dict)
    ignore_envs: list[str] = field(default_factory=list)
    tikz_enabled: bool = True

    def as_report(self) -> dict:
        return {
            "path": str(self.path) if self.path else None,
            "main": self.main, "exclude": self.exclude, "macro_files": self.macro_files,
            "ref_commands": self.ref_commands,
            "types": {k: {f: v for f, v in vars(t).items() if v is not None} for k, t in self.types.items()},
            "callouts": self.callouts, "ignore_envs": self.ignore_envs,
            "tikz": {"enabled": self.tikz_enabled},
        }


def config_home() -> Path:
    env = os.environ.get("TEXGRAPH_HOME")
    return Path(env).expanduser() if env else Path.home() / ".texgraph"


def find_config(root: Path, explicit: Path | None = None) -> Path | None:
    if explicit is not None:
        p = Path(explicit).expanduser()
        if not p.is_file():
            raise ConfigError(f"config file {p} not found")
        return p
    for cand in (root / FILENAME, config_home() / root.name / "config.toml"):
        if cand.is_file():
            return cand
    return None


def load_config(root: Path, explicit: Path | None = None) -> BookConfig:
    path = find_config(root, explicit)
    if path is None:
        return BookConfig()
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"{path}: invalid TOML: {exc}") from exc
    return parse_config(data, path)


def parse_config(data: dict, path: Path | None = None) -> BookConfig:
    where = str(path) if path else "config"

    def err(key: str, msg: str) -> ConfigError:
        return ConfigError(f"{where}: {key}: {msg}")

    def str_list(key: str) -> list[str]:
        v = data.get(key, [])
        if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
            raise err(key, "expected a list of strings")
        return list(v)

    unknown = sorted(set(data) - TOP_KEYS)
    if unknown:
        raise err(unknown[0], f"unknown key (allowed: {', '.join(sorted(TOP_KEYS))})")
    cfg = BookConfig(path=path)
    if "main" in data:
        if not isinstance(data["main"], str) or not data["main"].strip():
            raise err("main", "expected a file name")
        cfg.main = data["main"]
    cfg.exclude = str_list("exclude")
    cfg.macro_files = str_list("macro_files")
    cfg.ref_commands = [c.lstrip("\\") for c in str_list("ref_commands")]
    cfg.ignore_envs = str_list("ignore_envs")
    types = data.get("types", {})
    if not isinstance(types, dict):
        raise err("types", "expected a table of [types.<env>] tables")
    for env, spec in types.items():
        if not isinstance(spec, dict):
            raise err(f"types.{env}", "expected a table")
        t = TypeOverride()
        for k, v in spec.items():
            if k not in TYPE_KEYS:
                raise err(f"types.{env}.{k}", f"unknown key (allowed: {', '.join(TYPE_KEYS)})")
            if not isinstance(v, TYPE_KEYS[k]):
                raise err(f"types.{env}.{k}", f"expected {TYPE_KEYS[k].__name__}")
            setattr(t, k, v)
        cfg.types[env] = t
    callouts = data.get("callouts", {})
    if not isinstance(callouts, dict) or not all(isinstance(v, str) for v in callouts.values()):
        raise err("callouts", "expected a table of env = \"title prefix\"")
    cfg.callouts = dict(callouts)
    tikz = data.get("tikz", {})
    if not isinstance(tikz, dict):
        raise err("tikz", "expected a table")
    for k, v in tikz.items():
        if k != "enabled":
            raise err(f"tikz.{k}", "unknown key (allowed: enabled)")
        if not isinstance(v, bool):
            raise err("tikz.enabled", "expected bool")
        cfg.tikz_enabled = v
    return cfg


def apply_config(decl, cfg: BookConfig) -> None:
    """Merge the config into scanned Declarations (book declarations first, config wins)."""
    from .preamble import Callout, TheoremType
    from .tokenizer import tokenize

    for env, t in cfg.types.items():
        cur = decl.theorems.get(env)
        display = t.display or (cur.display if cur else env.capitalize())
        style = t.style or (cur.style if cur else "plain")
        if t.numbered is False:
            counter = None
        elif t.counter:
            counter = t.counter
        elif cur is not None and cur.counter is not None:
            counter = cur.counter
        else:
            counter = env
        if counter == env and env not in decl.own_counters:
            decl.own_counters[env] = cur.parent if cur else None
        decl.theorems[env] = TheoremType(env, display, counter, style, cur.parent if cur else None,
                                         abbrev_override=t.abbrev or (cur.abbrev_override if cur else None),
                                         tcb_prefix=cur.tcb_prefix if cur else None)
        decl.callouts.pop(env, None)
    for env, prefix in cfg.callouts.items():
        cur = decl.callouts.get(env)
        ue = decl.user_envs.get(env)
        title = tokenize(prefix, str(cfg.path or "config")) if prefix else (cur.title if cur else None)
        nargs = cur.nargs if cur else (ue.nargs if ue else 0)
        has_opt = cur.has_optional if cur else (ue.has_optional if ue else True)
        decl.callouts[env] = Callout(env, title, nargs, has_opt)
        decl.theorems.pop(env, None)   # a callout is never a node
    decl.ref_cmds |= set(cfg.ref_commands)
    decl.config_ref_cmds = set(cfg.ref_commands)
    decl.ignore_envs |= set(cfg.ignore_envs)
