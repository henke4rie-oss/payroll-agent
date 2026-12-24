#!/usr/bin/env python3
"""Generate TUNABLES.md: each constant and setting, its readers and its copies.

Stdlib only and deterministic: the same repo always gives the same file.

Found:
  - Python: module-level UPPER_CASE = literal; literal fields of *Settings/*Config
    classes; Field(min_length=..., le=...) limits; env reads like
    os.environ.get("X", default) or _int("X", 60).
  - JS/TS/Astro: UPPER_CASE consts, process.env.X ?? default, and numeric props,
    defaults and JSX props whose name hints at a limit (maxEmployees, glitchSpeed).
  - JSON with settings/config/tax/rates/tables/plans in its path: numeric leaves.
  - .claude/**/*.md frontmatter numbers (maxTurns).

Per tunable:
  readers  code that uses the name, as file::function (own definition excluded)
  tests    test files that use the name or the value
  docs     non-code files that name it (.env.example, README, yaml)
  copies   the same value written elsewhere: UI text, messages, docs. Matched by
           text, near a word from the name or in UI/doc files, so check each one.
  UNREAD   no code reads the name: changing it may do nothing.
History logs, vendor and lock files are skipped.

Usage:
  python scripts/gen_tunables.py          write TUNABLES.md
  python scripts/gen_tunables.py --check  exit 1 if TUNABLES.md is missing or stale
"""

from __future__ import annotations

import ast
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

Tunable = dict[str, Any]
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "TUNABLES.md"
CODE_EXT = {
    ".py",
    ".js",
    ".mjs",
    ".cjs",
    ".ts",
    ".tsx",
    ".jsx",
    ".astro",
    ".svelte",
    ".vue",
    ".gd",
    ".go",
    ".rs",
}
TEXT_EXT = CODE_EXT | {
    ".html",
    ".css",
    ".md",
    ".txt",
    ".json",
    ".yaml",
    ".yml",
    ".toml",
    ".ini",
    ".cfg",
    ".sh",
    ".sql",
    ".example",
    ".env",
}
SKIP_FILES = {
    "gen_tunables.py",
    "check_feature_map.py",
    "TUNABLES.md",
    "FEATURE_MAP.md",
    "package-lock.json",
    "pnpm-lock.yaml",
    "yarn.lock",
    "poetry.lock",
    "uv.lock",
}
UPPER = re.compile(r"^[A-Z][A-Z0-9_]{2,}$")
JS_CONST = re.compile(
    r"^\s*(?:export\s+)?(?:const|let|var)\s+([A-Z][A-Z0-9_]{2,})\s*"
    r"(?::\s*[\w<>\[\]| ]+)?=\s*"
    r"(-?\d[\d_]*(?:\.\d+)?|'[^'\n]{0,80}'|\"[^\"\n]{0,80}\"|`[^`\n$]{0,80}`|true|false)\s*;?\s*(?://.*)?$"
)
JS_ENV = re.compile(
    r"process\.env\.([A-Z][A-Z0-9_]{2,})\s*(?:\?\?|\|\|)\s*"
    r"(-?\d[\d_]*(?:\.\d+)?|'[^'\n]{0,80}'|\"[^\"\n]{0,80}\")"
)
KEY_HINT = re.compile(
    r"(max|min|limit|cap|timeout|delay|ttl|days|hours|minutes|seconds|ms$|speed|rate|threshold|ceiling|"
    r"retries|attempts|interval|window|budget|quota|per[A-Z_]|size)",
    re.IGNORECASE,
)
JS_PROP = re.compile(
    r"^\s*([A-Za-z_]\w*)\s*(?::|=)\s*(-?\d[\d_]*(?:\.\d+)?)\s*,?\s*(?://.*)?$"
)
JSX_PROP = re.compile(r"\b([A-Za-z_]\w*)=\{(-?\d[\d_]*(?:\.\d+)?)\}")
JSON_HINT = re.compile(
    r"(settings|config|tax|rates|tables|limits|plans|pricing|thresholds)", re.IGNORECASE
)
VENDOR = re.compile(
    r"(^|/)(vendor|third_party|node_modules|dist|build)/|\.min\.|bundle\.js$"
)
CONSTRAINTS = {
    "min_length",
    "max_length",
    "ge",
    "gt",
    "le",
    "lt",
    "max_digits",
    "decimal_places",
}
ENV_FUNC = re.compile(r"(env|^_?(int|float|bool|str|num)$)", re.IGNORECASE)
NUM_STR = re.compile(r"^-?\d+(\.\d+)?$")
FRONT_NUM = re.compile(r"^([A-Za-z_][\w-]*):\s*(\d+(?:\.\d+)?)\s*$")
MAX_LIST = 8


def tracked() -> list[str]:
    out = subprocess.run(
        ["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout
    files = []
    for f in out.splitlines():
        p = Path(f)
        if VENDOR.search(f):
            continue
        if p.name in SKIP_FILES or not (
            p.suffix in TEXT_EXT or p.name.startswith(".env")
        ):
            continue
        if (ROOT / f).is_file():
            files.append(f)
    return sorted(files)


def is_test(path: str) -> bool:
    p = path.lower()
    name = p.rsplit("/", 1)[-1]
    return (
        "/tests/" in "/" + p
        or "/test/" in "/" + p
        or "__tests__" in p
        or name.startswith("test_")
        or ".test." in name
        or ".spec." in name
        or name.endswith("_test.py")
        or name == "conftest.py"
    )


def read(path: str) -> str:
    try:
        return (ROOT / path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def literal(node: ast.AST) -> object | None:
    try:
        value: object = ast.literal_eval(node)
    except (ValueError, TypeError, SyntaxError, MemoryError, RecursionError):
        return None
    return value


def show(value: object, src: str | None = None) -> tuple[str, str]:
    """Return (display text, type name)."""
    if src is not None:
        text = src
    elif isinstance(value, (set, frozenset)):
        text = "{" + ", ".join(sorted(repr(v) for v in value)) + "}"
    elif isinstance(value, str):
        text = json.dumps(value)
    else:
        text = repr(value)
    text = " ".join(text.split())
    if len(text) > 70:
        text = text[:67] + "..."
    kind = type(value).__name__ if value is not None else "expr"
    return text, kind


UNITS = {
    "hours": ("hours", "hour", "h"),
    "minutes": ("minutes", "minute", "min"),
    "seconds": ("seconds", "s"),
    "days": ("days", "day"),
    "weeks": ("weeks", "week"),
}
DOC_EXT = {
    ".md",
    ".txt",
    ".rst",
    ".yaml",
    ".yml",
    ".toml",
    ".json",
    ".example",
    ".env",
    ".ini",
    ".cfg",
}
UI_EXT = {".html", ".astro", ".vue", ".svelte", ".tsx", ".jsx"}
STOP = {
    "max",
    "min",
    "default",
    "limit",
    "num",
    "count",
    "the",
    "size",
    "value",
    "per",
    "env",
    "app",
    "settings",
    "config",
    "total",
    "base",
    "len",
    "length",
    "number",
    "and",
    "for",
}


def expr_needles(src: str) -> list[str]:
    """Spellings for simple expressions like timedelta(hours=8) or time(7, 30)."""
    out = []
    for unit, n in re.findall(r"(hours|minutes|seconds|days|weeks)\s*=\s*(\d+)", src):
        out += [f"{n} {w}" for w in UNITS[unit][:2]] + [f"{n}{UNITS[unit][-1]}"]
    m = re.search(r"\(\s*(\d{1,2})\s*,\s*(\d{1,2})\s*[,)]", src)
    if m and int(m.group(1)) < 24 and int(m.group(2)) < 60:
        h, mi = int(m.group(1)), int(m.group(2))
        out += [f"{h:02d}:{mi:02d}", f"{h}:{mi:02d}"]
    return out


def tokens(name: str) -> list[str]:
    """Meaningful lowercase stems of a name: MAX_QUESTION_CHARS -> question, char."""
    parts = re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])|\d+", name.split(".")[-1])
    out = []
    for part in parts:
        w = part.lower()
        if len(w) < 3 or w in STOP or w.isdigit():
            continue
        out.append(w[:-1] if w.endswith("s") and len(w) > 4 else w)
    return out


def needles(value: object) -> list[str]:
    """Distinctive spellings of a value worth searching for elsewhere."""
    if isinstance(value, bool) or value is None:
        return []
    if isinstance(value, int):
        if abs(value) < 10:
            return []
        out = [str(value)]
        if abs(value) >= 1000:
            out += [f"{value:,}", f"{value:_}"]
        return out
    if isinstance(value, float):
        if value.is_integer():
            return needles(int(value)) + ([repr(value)] if abs(value) >= 10 else [])
        out = [repr(value)]
        if 0 < abs(value) < 1:
            out.append(f"{value * 100:g}%")
        return out
    if isinstance(value, str):
        v = value.strip()
        if 4 <= len(v) <= 80 and not v.isspace():
            return [v]
    return []


def tunable_value(value: object) -> bool:
    """Keep numbers, bools, short strings and small flat collections; drop text."""
    if value is None or isinstance(value, (bool, int, float)):
        return True
    if isinstance(value, str):
        return len(value) <= 60 and len(value.split()) <= 4
    if isinstance(value, (tuple, list, set, frozenset)):
        return len(value) <= 12 and all(
            isinstance(v, (int, float, str)) and tunable_value(v) for v in value
        )
    if isinstance(value, dict):
        return len(value) <= 8 and all(
            isinstance(v, (int, float, bool)) for v in value.values()
        )
    return False


def py_tunables(path: str, text: str) -> list[Tunable]:
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return []
    found = []

    def add(name: str, node: ast.AST, line: int, env: str | None = None) -> None:
        value = literal(node)
        src = None if value is not None else ast.get_source_segment(text, node)
        if value is None and (src is None or len(src) > 120 or "\n" in src):
            return
        if value is None and not re.search(r"\d", src or ""):
            return
        if not tunable_value(value):
            return
        disp, kind = show(value, src)
        found.append(
            {
                "name": name,
                "path": path,
                "line": line,
                "value": value,
                "show": disp,
                "type": kind,
                "env": env,
            }
        )

    for node in tree.body:
        targets: list[str] = []
        val: ast.AST
        if isinstance(node, ast.Assign):
            targets = [t.id for t in node.targets if isinstance(t, ast.Name)]
            val = node.value
        elif (
            isinstance(node, ast.AnnAssign)
            and isinstance(node.target, ast.Name)
            and node.value is not None
        ):
            targets = [node.target.id]
            val = node.value
        for name in targets:
            if UPPER.match(name):
                add(name, val, node.lineno)
        if isinstance(node, ast.ClassDef) and re.search(
            r"(Settings|Config)$", node.name
        ):
            for item in node.body:
                if (
                    isinstance(item, ast.AnnAssign)
                    and isinstance(item.target, ast.Name)
                    and item.value is not None
                ):
                    name = item.target.id
                    if name.startswith("_") or name == "model_config":
                        continue
                    val = item.value
                    if isinstance(val, ast.Call) and val.args:  # Field(default, ...)
                        val = val.args[0]
                    elif isinstance(val, ast.Call):
                        kw = {k.arg: k.value for k in val.keywords}
                        val = kw.get("default", val)
                    if literal(val) is not None:
                        add(f"{node.name}.{name}", val, item.lineno, env=name.upper())
    for cls in ast.walk(tree):
        if not isinstance(cls, ast.ClassDef):
            continue
        for item in cls.body:
            if not (
                isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name)
            ):
                continue
            if not (
                isinstance(item.value, ast.Call)
                and ast.unparse(item.value.func).endswith("Field")
            ):
                continue
            for kwarg in item.value.keywords:
                if kwarg.arg in CONSTRAINTS and isinstance(
                    literal(kwarg.value), (int, float)
                ):
                    add(
                        f"{cls.name}.{item.target.id}.{kwarg.arg}",
                        kwarg.value,
                        item.lineno,
                    )
                    found[-1]["leaf"] = cls.name
                    found[-1]["small_ok"] = True
    for call in ast.walk(tree):
        if not isinstance(call, ast.Call) or len(call.args) < 2:
            continue
        func = ast.unparse(call.func)
        if func.endswith(("environ.get", "getenv")) or ENV_FUNC.search(
            func.rsplit(".", 1)[-1]
        ):
            key = literal(call.args[0])
            if isinstance(key, str) and UPPER.match(key):
                add(key, call.args[1], call.lineno, env=key)
                line_text = text.splitlines()[call.lineno - 1]
                m = re.match(r"^\s*(?:self\.)?([A-Za-z_]\w*)\s*(?::[^=]+)?=", line_text)
                if m and found and found[-1]["name"] == key and m.group(1) != key:
                    found[-1]["alias"] = m.group(1)
    return found


def js_tunables(path: str, text: str) -> list[Tunable]:
    found = []
    for i, line in enumerate(text.splitlines(), 1):
        for rx, env in ((JS_CONST, False), (JS_ENV, True)):
            m = rx.search(line) if env else rx.match(line)
            if not m:
                continue
            raw = m.group(2)
            if raw[0] in "'\"`":
                value: object = raw[1:-1]
            elif raw in ("true", "false"):
                value = raw == "true"
            else:
                num = raw.replace("_", "")
                value = float(num) if "." in num else int(num)
            if not tunable_value(value):
                continue
            disp, kind = show(value)
            found.append(
                {
                    "name": m.group(1),
                    "path": path,
                    "line": i,
                    "value": value,
                    "show": disp,
                    "type": kind,
                    "env": m.group(1) if env else None,
                }
            )
    return found


def js_props(path: str, text: str) -> list[Tunable]:
    """Limit-named numeric props, defaults and JSX props (maxEmployees: 15)."""
    found = []
    for i, line in enumerate(text.splitlines(), 1):
        hits = [m.groups() for m in JSX_PROP.finditer(line)]
        m = JS_PROP.match(line)
        if m:
            hits.append(m.groups())
        for key, raw in hits:
            if UPPER.match(key) or not KEY_HINT.search(key):
                continue
            num = raw.replace("_", "")
            value: object = float(num) if "." in num else int(num)
            disp, kind = show(value)
            found.append(
                {
                    "name": key,
                    "path": path,
                    "line": i,
                    "value": value,
                    "show": disp,
                    "type": kind,
                    "env": None,
                    "leaf": key,
                }
            )
    return found


def json_tunables(path: str, text: str) -> list[Tunable]:
    try:
        data = json.loads(text)
    except ValueError:
        return []
    found = []

    def walk(obj: object, key: str) -> None:
        if isinstance(obj, dict):
            for k, v in obj.items():
                walk(v, f"{key}.{k}" if key else str(k))
        elif isinstance(obj, list):
            return  # rows of a table: not single tunables
        elif isinstance(obj, str) and NUM_STR.match(obj):
            disp, kind = show(obj)
            found.append(
                {
                    "name": key,
                    "path": path,
                    "line": 0,
                    "value": float(obj) if "." in obj else int(obj),
                    "show": disp,
                    "type": "numeric str",
                    "env": None,
                    "leaf": key.rsplit(".", 1)[-1],
                }
            )
        elif isinstance(obj, (int, float)) and not isinstance(obj, bool):
            disp, kind = show(obj)
            found.append(
                {
                    "name": key,
                    "path": path,
                    "line": 0,
                    "value": obj,
                    "show": disp,
                    "type": kind,
                    "env": None,
                    "leaf": key.rsplit(".", 1)[-1],
                }
            )

    walk(data, "")
    return found


def front_tunables(path: str, text: str) -> list[Tunable]:
    if not text.startswith("---"):
        return []
    found = []
    for i, line in enumerate(text.splitlines()[1:40], 2):
        if line.strip() == "---":
            break
        m = FRONT_NUM.match(line)
        if m:
            raw = m.group(2)
            value: object = float(raw) if "." in raw else int(raw)
            disp, kind = show(value)
            found.append(
                {
                    "name": m.group(1),
                    "path": path,
                    "line": i,
                    "value": value,
                    "show": disp,
                    "type": kind,
                    "env": None,
                    "leaf": m.group(1),
                    "front": True,
                }
            )
    return found


def collect(files: list[str], texts: dict[str, str]) -> list[Tunable]:
    out = []
    for f in files:
        if is_test(f) or re.search(
            r"(^|/)(seed|seeds|fixtures?|migrations|versions|locales?|i18n)(/|\.|_)", f
        ):
            continue
        p = Path(f)
        text = texts[f]
        if p.suffix == ".py":
            out += py_tunables(f, text)
        elif p.suffix in CODE_EXT:
            out += js_tunables(f, text) + js_props(f, text)
        elif (
            p.suffix == ".json"
            and JSON_HINT.search(f)
            and not p.name.startswith(("package", "tsconfig"))
        ):
            leaves = json_tunables(f, text)
            if len(leaves) <= 120:
                out += leaves
        elif p.suffix == ".md" and "/.claude/" in "/" + f:
            out += front_tunables(f, text)
    seen = set()
    unique = []
    for t in sorted(out, key=lambda t: (t["path"], t["line"], t["name"])):
        key = (t["path"], t["line"], t["name"])
        if key not in seen:
            seen.add(key)
            unique.append(t)
    counts: dict[tuple[str, str], int] = {}
    for t in unique:
        counts[(t["path"], t["name"])] = counts.get((t["path"], t["name"]), 0) + 1
    for t in unique:
        t["repeat"] = counts[(t["path"], t["name"])] > 1
    return unique


def word(term: str) -> re.Pattern[str]:
    numeric = bool(re.match(r"^-?[\d.,_]+%?$", term))
    left = (
        (r"(?<![\d.])" if numeric else r"(?<!\w)")
        if term[0].isalnum() or term[0] == "-"
        else ""
    )
    right = (r"(?![\w]|\.\d)" if numeric else r"(?!\w)") if term[-1].isalnum() else ""
    return re.compile(left + re.escape(term) + right)


HISTORY = re.compile(
    r"(^|/)([\w-]*LOG[\w-]*\.md|CHANGELOG[\w.-]*|HISTORY[\w.-]*)$|(^|/)(done|archive|overnight)/",
    re.IGNORECASE,
)
ATTR = re.compile(
    r"\b(maxlength|minlength|max|min|size|step|maxLength|minLength)\s*[=:]\s*[\"'{]?\s*(-?[\d.]+)"
)


def distinctive(value: object) -> bool:
    """A value rare enough to count as a copy without the name nearby."""
    if isinstance(value, str):
        return True
    if isinstance(value, float) and not value.is_integer():
        return True
    if not isinstance(value, (int, float)):
        return False
    return abs(value) >= 1000 or (abs(value) >= 100 and value % 100 != 0)


def py_scopes(text: str) -> dict[int, str]:
    """Line number -> innermost function or class name, for Python files."""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return {}
    scope: dict[int, str] = {}

    def visit(node: ast.AST, name: str | None) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                inner = child.name
                end = getattr(child, "end_lineno", child.lineno)
                for ln in range(child.lineno, end + 1):
                    scope[ln] = inner
                visit(child, inner)
            else:
                visit(child, name)

    visit(tree, None)
    return scope


def describe(
    t: Tunable,
    files: list[str],
    lines: dict[str, list[str]],
    scopes: dict[str, dict[int, str]],
    texts_joined: dict[str, str],
) -> str:
    short = t.get("leaf") or t["name"].rsplit(".", 1)[-1]
    names = (
        {short}
        | ({t["env"]} if t.get("env") else set())
        | ({t["alias"]} if t.get("alias") else set())
    )
    is_def = re.compile(
        rf"^\s*['\"]?{re.escape(short)}['\"]?\??\s*[:=]\s*(-?\d|['\"]-?\d|number|string|boolean)"
    )
    front = bool(t.get("front"))
    name_rx = [] if front else [word(n) for n in sorted(names)]
    spellings = needles(t["value"])
    if t["value"] is None:
        spellings = expr_needles(t["show"])
    if t.get("small_ok") and not spellings and isinstance(t["value"], (int, float)):
        spellings = [str(t["value"])]
    value_rx = [word(n) for n in spellings]
    loose = (t["value"] is None or distinctive(t["value"])) and not t.get("small_ok")
    stems = [Path(t["path"]).stem.lower()] if front else tokens(short)
    readers: dict[str, int] = {}
    tests: dict[str, int] = {}
    docs: dict[str, int] = {}
    copies: dict[str, int] = {}
    quick = sorted(names | set(spellings)) if not front else sorted(set(spellings))
    for f in files:
        if HISTORY.search(f):
            continue  # history logs record old values; they are not copies to update
        if not any(q in texts_joined[f] for q in quick):
            continue
        ext = Path(f).suffix if not Path(f).name.startswith(".env") else ".env"
        for i, line in enumerate(lines[f], 1):
            if f == t["path"] and i == t["line"]:
                continue
            if t.get("leaf") and (
                is_def.search(line) or (t["line"] == 0 and f == t["path"])
            ):
                continue  # a sibling definition or type declaration, not a reader
            if any(r.search(line) for r in name_rx):
                bucket = tests if is_test(f) else docs if ext in DOC_EXT else readers
                fn = scopes.get(f, {}).get(i)
                key = f"{f}::{fn}" if fn else f
                bucket[key] = bucket.get(key, 0) + 1
            elif value_rx and any(r.search(line) for r in value_rx):
                low = line.lower()
                near = any(st in low for st in stems)
                ui_or_doc = ext in UI_EXT or ext in DOC_EXT or is_test(f)
                attr = ext in UI_EXT and any(
                    m.group(2) in spellings for m in ATTR.finditer(line)
                )
                if (
                    near
                    or attr
                    or (loose and ui_or_doc)
                    or (isinstance(t["value"], str))
                ):
                    bucket = tests if is_test(f) else copies
                    bucket[f] = bucket.get(f, 0) + 1

    def fmt(d: dict[str, int]) -> str:
        scoped = {k.split("::")[0] for k in d if "::" in k}
        d = {k: n for k, n in d.items() if "::" in k or k not in scoped}
        items = [f"`{f}`" + (f"x{n}" if n > 1 else "") for f, n in sorted(d.items())]
        if len(items) > MAX_LIST:
            items = [*items[:MAX_LIST], f"+{len(items) - MAX_LIST} more"]
        return ", ".join(items)

    where = (
        f"`{t['path']}::{t['name']}`"
        if t["line"]
        else f"`{t['path']}` key `{t['name']}`"
    )
    if t.get("repeat"):
        where += f" (line {t['line']})"
    parts = [f"- {where} = {t['show']} ({t['type']})"]
    if t.get("env"):
        parts.append(
            f"env `{t['env']}`" + (f" -> `{t['alias']}`" if t.get("alias") else "")
        )
    if readers:
        parts.append("readers: " + fmt(readers))
    if tests:
        parts.append("tests: " + fmt(tests))
    if docs:
        parts.append("docs: " + fmt(docs))
    if copies:
        parts.append("copies: " + fmt(copies))
    if front:
        parts.append("read by the agent runtime from this file")
    elif not readers:
        parts.append("UNREAD (no code reads this name; changing it may do nothing)")
    return " | ".join(parts)


def render() -> str:
    files = tracked()
    texts = {f: read(f) for f in files}
    lines = {f: texts[f].splitlines() for f in files}
    scopes = {f: py_scopes(texts[f]) for f in files if f.endswith(".py")}
    rows = [describe(t, files, lines, scopes, texts) for t in collect(files, texts)]
    head = (
        "# Tunables (generated)\n\n"
        "Generated by `scripts/gen_tunables.py`; do not edit by hand. "
        "After changing a constant or setting, run it, then update every listed "
        "reader, copy and test.\n"
        "Format: `owner::NAME` = value (type) | env | readers | tests | docs | "
        "copies (same value written "
        "elsewhere: UI text, messages, docs) | UNREAD.\n"
        "readers are `file::function`; docs name it; history logs are skipped. "
        "Value copies are matched by text, so check each one.\n\n"
    )
    return head + ("\n".join(rows) if rows else "_No tunables found._") + "\n"


def main(argv: list[str]) -> int:
    text = render()
    if "--check" in argv:
        current = OUT.read_text(encoding="utf-8") if OUT.exists() else ""
        if current != text:
            print(
                "TUNABLES.md is stale or missing: "
                "run python scripts/gen_tunables.py and commit it."
            )
            return 1
        print(f"TUNABLES.md up to date ({text.count(chr(10) + '- ')} tunables)")
        return 0
    OUT.write_text(text, encoding="utf-8")
    print(
        f"wrote TUNABLES.md ({text.count(chr(10) + '- ')} tunables, "
        f"{len(text.encode())} bytes)"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
