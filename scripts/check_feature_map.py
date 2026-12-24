#!/usr/bin/env python3
"""Check FEATURE_MAP.md against the repo. Stdlib only.

1. Every `path` or `path::symbol` in backticks must exist (stale maps mislead agents).
2. Every tracked source file must be named in the map, directly or by a `folder/`.

Usage: python scripts/check_feature_map.py [--strict]
  exit 1 on a broken reference; with --strict also on an unmapped source file.
Skip folders with a line in the map:  <!-- map-ignore: tests/ assets/ -->
Runtime (not in git) paths: write them as `ENV_VAR/sub/` or `~/...` and they are not checked.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MAP = ROOT / "FEATURE_MAP.md"
SOURCE_EXT = {
    ".py",
    ".js",
    ".mjs",
    ".ts",
    ".tsx",
    ".jsx",
    ".html",
    ".css",
    ".gd",
    ".sql",
    ".sh",
    ".go",
    ".rs",
    ".vue",
    ".svelte",
}
TICKS = re.compile(r"`([^`\n]+)`")
PATHLIKE = re.compile(r"^[\w.@/-]+(/|\.\w{1,5})(::[\w.]+)?$")


def tracked() -> list[str]:
    out = subprocess.run(
        ["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout
    return [line for line in out.splitlines() if line]


def refs(text: str) -> set[str]:
    found = set()
    for span in TICKS.findall(text):
        span = span.strip()
        if " " in span or "*" in span or "://" in span or span.startswith(("-", "~", "$")):
            continue
        if re.match(r"^[A-Z][A-Z0-9_]+/", span):
            continue  # runtime folder under an env var, e.g. `APP_HOME/cache/`
        if PATHLIKE.match(span) and ("/" in span or "." in span.split("::")[0]):
            found.add(span)
    return found


def symbol_in(file: Path, symbol: str) -> bool:
    name = symbol.split(".")[-1]
    try:
        body = file.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    return re.search(rf"\b{re.escape(name)}\b", body) is not None


def main(argv: list[str]) -> int:
    if not MAP.exists():
        print("FEATURE_MAP.md missing")
        return 1
    text = MAP.read_text(encoding="utf-8")
    files = tracked()
    fileset = set(files)
    broken = []
    paths = set()
    for ref in sorted(refs(text)):
        path, _, symbol = ref.partition("::")
        target = ROOT / path
        is_dir = path.endswith("/")
        exists = target.is_dir() if is_dir else (path in fileset or target.is_file())
        if not exists:
            # bare names like `pace.py` or `config.json` are fine if unique-ish and present
            # somewhere
            if "/" not in path and any(f.endswith("/" + path) or f == path for f in files):
                paths.add(path)
                continue
            if "/" not in path:
                continue  # not meant as a repo path (e.g. a home-folder file name)
            broken.append(f"missing path: {ref}")
            continue
        paths.add(path)
        if symbol and not is_dir and not symbol_in(target, symbol):
            broken.append(f"missing symbol: {ref}")
    ignore: list[str] = []
    for m in re.finditer(r"<!--\s*map-ignore:(.*?)-->", text):
        ignore += m.group(1).split()
    dirs = tuple(p for p in paths if p.endswith("/"))
    unmapped = [
        f
        for f in files
        if Path(f).suffix in SOURCE_EXT
        and not f.startswith(tuple(ignore))
        and f not in paths
        and not f.startswith(dirs)
        and Path(f).name != "__init__.py"
    ]
    source = [
        f
        for f in files
        if Path(f).suffix in SOURCE_EXT
        and not f.startswith(tuple(ignore))
        and Path(f).name != "__init__.py"
    ]
    for line in broken:
        print("BROKEN", line)
    for f in unmapped:
        print("UNMAPPED", f)
    print(
        f"{len(paths)} refs ok, {len(broken)} broken, "
        f"{len(source) - len(unmapped)}/{len(source)} source files mapped"
    )
    if broken or ("--strict" in argv and unmapped):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
