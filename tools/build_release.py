#!/usr/bin/env python3
"""Build a beginner-friendly source release zip without repository metadata."""

from pathlib import Path
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "dist" / "spool-for-plex-0.1.0.zip"
INCLUDE_DIRS = {"src", "docs", "examples", "tools"}
INCLUDE_FILES = {
    ".dockerignore",
    "AGENTS.md",
    "Dockerfile",
    "LICENSE",
    "README.md",
    "config.example.json",
    "docker-compose.yml",
    "pyproject.toml",
    "setup.cfg",
    "setup.py",
    "run_broker.py",
    "ruff.toml",
}
SKIP_NAMES = {"__pycache__", ".pytest_cache"}
SKIP_SUFFIXES = {".pyc", ".pyo", ".log"}


def included(path: Path) -> bool:
    rel = path.relative_to(ROOT)
    if any(part in SKIP_NAMES for part in rel.parts):
        return False
    if path.suffix in SKIP_SUFFIXES:
        return False
    if len(rel.parts) == 1:
        return rel.name in INCLUDE_FILES
    return rel.parts[0] in INCLUDE_DIRS


def main() -> int:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    if OUT.exists():
        OUT.unlink()
    with zipfile.ZipFile(OUT, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(ROOT.rglob("*")):
            if not path.is_file() or not included(path):
                continue
            archive.write(path, Path("spool-for-plex") / path.relative_to(ROOT))
    print(OUT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
