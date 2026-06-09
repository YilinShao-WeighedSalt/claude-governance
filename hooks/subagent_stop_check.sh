#!/usr/bin/env bash
# Stop / SubagentStop hook. Runs make check-fast (ruff only).
#
# Enforcement is ROLE-SCOPED (gap fix): check-fast lints src/tests, which ONLY the
# code-writing roles touch. A read-only role (researcher/reviewer/approver/
# harness-auditor) can never cause a ruff failure in src/tests — its writes land in
# research/reviews/approvals/audits — so a failure at its Stop is necessarily
# PRE-EXISTING and not its to fix. Blocking it merely traps it off-brief (this is
# exactly what happened: a research subagent, trapped here, ran `ruff format` on the
# tree it was forbidden to touch). So for those roles the check is ADVISORY (report,
# do not block). For builder / orchestrator (the code writers) it still BLOCKS — the
# build-discipline gate is unchanged. Fail-safe: unknown/empty role -> enforce.

set -u

cat >/dev/null || true

# Portable repo-root: CLAUDE_PROJECT_DIR (set by Claude Code) else this script's
# location (harness/hooks/<file>.sh -> ../.. = repo root). No hardcoded abs path.
REPO_ROOT="${CLAUDE_PROJECT_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)}"
cd "${REPO_ROOT}"

# Active role (active spawn takes precedence over the top-level orchestrator role).
ROLE="$(python3 - <<'PY' 2>/dev/null || true
import json
try:
    d = json.load(open(".harness/active-agent.json"))
    spawns = d.get("spawns") or []
    r = (spawns[-1].get("role") if spawns else d.get("role")) or {}
    print(r.get("name", "") if isinstance(r, dict) else "")
except Exception:
    print("")
PY
)"

if command -v make >/dev/null 2>&1; then
    CHECK_CMD="make check-fast"
else
    CHECK_CMD="python3 -m ruff format --check src tests && python3 -m ruff check src tests"
fi

if ! eval "${CHECK_CMD}" >&2; then
    case "${ROLE}" in
        researcher | reviewer | approver | harness-auditor)
            echo "[subagent_stop_check] check-fast failed, but role='${ROLE}' is read-only (does not write src/tests) -> ADVISORY, not blocking." >&2
            exit 0
            ;;
        *)
            echo "[subagent_stop_check] check-fast failed for role='${ROLE:-orchestrator/builder}'. Not stopping." >&2
            cat <<'JSON'
{"decision":"block","reason":"check-fast (ruff format-check + ruff check) reported issues. Address and try again."}
JSON
            exit 2
            ;;
    esac
fi

echo "[subagent_stop_check] check-fast passed (role='${ROLE:-orchestrator}')." >&2
exit 0
