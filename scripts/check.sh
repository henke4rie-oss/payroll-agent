#!/usr/bin/env bash
# One gate for strict types and lint. Same file in every repo (copied from the playbook).
# Exit 0 only when every check passes. Run it before every commit; CI runs it too.
#
# Usage: scripts/check.sh          check only
#        scripts/check.sh --fix    let ruff / eslint fix what they can, then check
#
# Python: every folder (the repo root, or one level down) whose pyproject.toml has a
#         [tool.mypy] section gets `ruff check`, `ruff format --check` and `mypy`.
# JS/TS:  every folder (root, or one level down) whose package.json has a "typecheck"
#         or "lint" script gets `npm run typecheck` and `npm run lint`.
set -u

root=$(git rev-parse --show-toplevel 2>/dev/null || (cd "$(dirname "$0")/.." && pwd))
cd "$root" || exit 1
fix=0
[ "${1:-}" = "--fix" ] && fix=1
fail=0
ran=0

run() {
  echo "-> $*"
  if ! "$@"; then
    echo "FAILED: $*" >&2
    fail=1
  fi
}

pick_python() {
  local dir=$1
  for cand in "$root/$dir/.venv/bin/python" "$root/.venv/bin/python"; do
    [ -x "$cand" ] && { echo "$cand"; return; }
  done
  command -v python3 || command -v python
}

tool() {
  local py=$1 name=$2
  shift 2
  if "$py" -c "import $name" 2>/dev/null; then
    "$py" -m "$name" "$@"
  elif command -v "$name" >/dev/null 2>&1; then
    "$name" "$@"
  else
    echo "$name is not installed. Install the dev requirements first." >&2
    return 1
  fi
}

in_dir() {
  local d=$1
  shift
  (cd "$d" && "$@")
}

dirs=(.)
for d in */; do
  d=${d%/}
  case "$d" in node_modules | .venv | venv | dist | build) continue ;; esac
  dirs+=("$d")
done

for d in "${dirs[@]}"; do
  if [ -f "$d/pyproject.toml" ] && grep -q '^\[tool\.mypy\]' "$d/pyproject.toml"; then
    py=$(pick_python "$d")
    ran=1
    echo "== Python: $d"
    if [ "$fix" -eq 1 ]; then
      in_dir "$d" tool "$py" ruff check --fix . || true
      in_dir "$d" tool "$py" ruff format . || true
    fi
    run in_dir "$d" tool "$py" ruff check .
    run in_dir "$d" tool "$py" ruff format --check .
    run in_dir "$d" tool "$py" mypy
  fi
  if [ -f "$d/package.json" ]; then
    has_tc=$(grep -c '"typecheck"[[:space:]]*:' "$d/package.json")
    has_lint=$(grep -c '"lint"[[:space:]]*:' "$d/package.json")
    [ "$has_tc" -eq 0 ] && [ "$has_lint" -eq 0 ] && continue
    ran=1
    echo "== JS/TS: $d"
    if [ "$fix" -eq 1 ] && [ "$has_lint" -gt 0 ]; then
      (cd "$d" && npm run --silent lint -- --fix) || true
    fi
    [ "$has_tc" -gt 0 ] && run npm --prefix "$d" run --silent typecheck
    [ "$has_lint" -gt 0 ] && run npm --prefix "$d" run --silent lint
  fi
done

if [ "$ran" -eq 0 ]; then
  echo "No checks configured: add [tool.mypy] to pyproject.toml or a typecheck/lint script to package.json." >&2
  exit 1
fi
if [ "$fail" -ne 0 ]; then
  echo "Checks FAILED. Fix the errors above before committing." >&2
  exit 1
fi
echo "All type and lint checks passed."
