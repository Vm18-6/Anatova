"""Build ANATOVA_2.0.zip from the working tree.

Excludes secrets and machine-local/generated material (.env, virtualenv, node_modules, build output, database files,
uploads, caches, test artefacts) and then scans the archive: the build FAILS if any value from .env or any key-shaped
string is found inside it.

Usage:  python scripts/package.py [output.zip]
"""

from __future__ import annotations

import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT.parent / "ANATOVA_2.0.zip"
TOP = "ANATOVA_2.0"

EXCLUDE_DIRS = {".venv", "venv", "node_modules", "dist", ".data", ".tools", "__pycache__", ".pytest_cache", ".git", "test-results", "playwright-report", "uploads", ".auth", ".vite", ".claude"}
EXCLUDE_FILES = {".env", ".DS_Store", "Thumbs.db"}
EXCLUDE_SUFFIX = {".pyc", ".pyo", ".log", ".sqlite", ".sqlite3", ".db", ".zip", ".tsbuildinfo"}
FAKE_MARKER = re.compile(rb"TEST|ANOTHERKEY|UNKNOWNKEY|EXAMPLE|FAKE|DUMMY|PLACEHOLDER")  # obvious fixtures used by the redaction tests
KEY_SHAPES = re.compile(rb"(gsk_[A-Za-z0-9]{20,}|xai-[A-Za-z0-9]{20,}|sk-[A-Za-z0-9_\-]{30,}|AIza[0-9A-Za-z_\-]{30,}|-----BEGIN [A-Z ]*PRIVATE KEY-----)")


def wanted(p: Path) -> bool:
    rel = p.relative_to(ROOT)
    if any(part in EXCLUDE_DIRS for part in rel.parts[:-1]):
        return False
    return p.name not in EXCLUDE_FILES and p.suffix.lower() not in EXCLUDE_SUFFIX


def env_secret_values() -> list[bytes]:
    env = ROOT / ".env"
    vals: list[bytes] = []
    if env.exists():
        for line in env.read_text(encoding="utf-8", errors="ignore").splitlines():
            m = re.match(r"\s*([A-Z0-9_]*(?:KEY|SECRET|PASSWORD|TOKEN)[A-Z0-9_]*)\s*=\s*(.+?)\s*$", line)
            if m:
                v = m.group(2).split(" #")[0].strip().strip("\"'")
                if len(v) >= 8:
                    vals.append(v.encode())
    return vals


def main() -> None:
    files = sorted(p for p in ROOT.rglob("*") if p.is_file() and wanted(p))
    secrets_ = env_secret_values()
    problems: list[str] = []
    OUT.parent.mkdir(parents=True, exist_ok=True)
    if OUT.exists():
        OUT.unlink()
    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for p in files:
            data = p.read_bytes()
            rel = p.relative_to(ROOT).as_posix()
            if any(not FAKE_MARKER.search(m.group(0)) for m in KEY_SHAPES.finditer(data)):
                problems.append(f"{rel}: contains a key-shaped string")
            problems += [f"{rel}: contains a value from .env" for s in secrets_ if s in data]
            z.writestr(f"{TOP}/{rel}", data)
    if problems:
        OUT.unlink()
        print("PACKAGING ABORTED - secrets found:\n  " + "\n  ".join(problems))
        sys.exit(1)
    print(f"{OUT}  ({OUT.stat().st_size / 1e6:.1f} MB, {len(files)} files) - secret scan clean")


if __name__ == "__main__":
    main()
