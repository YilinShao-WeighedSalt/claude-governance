#!/usr/bin/env bash
# PostToolUse hook: run ruff on edited Python files.
# Non-blocking — agent sees errors inline and decides whether to fix.

set -u

PAYLOAD="$(cat || true)"

file_path="$(printf '%s' "${PAYLOAD}" \
    | python3 -c '
import json, sys
try:
    d = json.load(sys.stdin)
except Exception:
    print("")
    sys.exit(0)
ti = d.get("tool_input", {}) or {}
print(ti.get("file_path") or ti.get("notebook_path") or "")
')"

if [[ -z "${file_path}" ]]; then
    exit 0
fi
if [[ "${file_path}" != *.py ]]; then
    exit 0
fi
if [[ ! -f "${file_path}" ]]; then
    exit 0
fi

if ! command -v ruff >/dev/null 2>&1; then
    RUFF=( python3 -m ruff )
else
    RUFF=( ruff )
fi

fail=0
if ! "${RUFF[@]}" format --check "${file_path}" >&2; then
    fail=1
fi
if ! "${RUFF[@]}" check "${file_path}" >&2; then
    fail=1
fi
if [[ ${fail} -ne 0 ]]; then
    echo "[posttooluse_python.sh] ruff reported issues in ${file_path}; please address." >&2
fi
exit 0
