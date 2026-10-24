"""texgraph: theorem dependency explorer for LaTeX textbooks."""
from importlib.metadata import PackageNotFoundError, version as _version
from pathlib import Path

try:
    __version__ = _version("texgraph")
except PackageNotFoundError:   # running from a source tree without an install
    __version__ = "0+unknown"

PACKAGE_DIR = Path(__file__).resolve().parent
REPO_ROOT = PACKAGE_DIR.parent
FRONTEND_DIST = PACKAGE_DIR / "_static"          # built by `npm run build` in frontend/
CACHE_ROOT = Path.home() / ".texgraph"
# the wheel ships the sample book inside the package; a source checkout has it under examples/
SAMPLE_BOOK = next((p for p in (PACKAGE_DIR / "_examples" / "sample-book", REPO_ROOT / "examples" / "sample-book")
                    if p.is_dir()), REPO_ROOT / "examples" / "sample-book")
