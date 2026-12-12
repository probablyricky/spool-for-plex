#!/usr/bin/env python3
"""Build and verify a beginner-friendly source release zip without repository metadata."""

import hashlib
from pathlib import Path
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
VERSION = "0.1.0"
OUT = ROOT / "dist" / f"spool-for-plex-{VERSION}.zip"
CHECKSUM_OUT = OUT.with_suffix(OUT.suffix + ".sha256")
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
REQUIRED_ARCHIVE_FILES = {
    "spool-for-plex/README.md",
    "spool-for-plex/Dockerfile",
    "spool-for-plex/docker-compose.yml",
    "spool-for-plex/config.example.json",
    "spool-for-plex/docs/setup.md",
    "spool-for-plex/docs/gumroad/customer-install.md",
    "spool-for-plex/tools/prelaunch_smoke.py",
}
FORBIDDEN_ARCHIVE_PARTS = {".git", ".env", ".env.local", "__pycache__", ".pytest_cache", ".ruff_cache"}
SKIP_NAMES = {"__pycache__", ".pytest_cache", ".ruff_cache"}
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


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_archive(path: Path) -> list[str]:
    errors: list[str] = []
    with zipfile.ZipFile(path) as archive:
        bad_member = archive.testzip()
        if bad_member:
            errors.append(f"corrupt zip member: {bad_member}")
        names = archive.namelist()
        missing = sorted(REQUIRED_ARCHIVE_FILES.difference(names))
        if missing:
            errors.append("missing required customer files: " + ", ".join(missing))
        forbidden = [
            name
            for name in names
            if any(part in FORBIDDEN_ARCHIVE_PARTS for part in Path(name).parts)
            or Path(name).name.startswith(".env")
        ]
        if forbidden:
            errors.append("forbidden local files in archive: " + ", ".join(sorted(forbidden)[:5]))
        if len(names) < 20:
            errors.append("archive is unexpectedly small")
    return errors


def main() -> int:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    if OUT.exists():
        OUT.unlink()
    with zipfile.ZipFile(OUT, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(ROOT.rglob("*")):
            if not path.is_file() or not included(path):
                continue
            archive.write(path, Path("spool-for-plex") / path.relative_to(ROOT))

    errors = verify_archive(OUT)
    if errors:
        for error in errors:
            print(f"release verification failed: {error}", file=sys.stderr)
        return 1

    digest = sha256_file(OUT)
    CHECKSUM_OUT.write_text(f"{digest}  {OUT.name}\n", encoding="utf-8")
    print(OUT)
    print(f"sha256: {digest}")
    print(CHECKSUM_OUT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
