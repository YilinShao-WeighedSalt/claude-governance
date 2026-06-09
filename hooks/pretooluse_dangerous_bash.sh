#!/usr/bin/env bash
# PreToolUse hook: deny dangerous Bash patterns for ALL roles.
#
# Blocks: rm -rf broad targets, git push --force, gh pr merge,
#         chmod -R, curl/wget piped to shell.

set -u

PAYLOAD="$(cat || true)"

command="$(printf '%s' "${PAYLOAD}" | python3 -c '
import json, sys
try:
    d = json.load(sys.stdin)
except Exception:
    print("")
    sys.exit(0)
print((d.get("tool_input") or {}).get("command", "") or "")
')"

if [[ -z "${command}" ]]; then
    cat <<'JSON'
{"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"allow","permissionDecisionReason":"dangerous-bash hook: no command"}}
JSON
    exit 0
fi

deny() {
    local reason="$1"
    python3 - "$reason" <<'PY'
import json, sys
print(json.dumps({"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"deny","permissionDecisionReason":sys.argv[1]}}))
PY
    echo "[dangerous-bash] DENY: ${reason}" >&2
    exit 2
}

DANGEROUS_TARGET='(/[[:space:]]*$|/(workspaces?|home|root|usr|var|etc|bin|lib|sbin|boot|dev|proc|sys|opt|srv|mnt|media)([/[:space:]]|$)|\$HOME|\$WORKSPACE|~([^[:alnum:]_/]|$)|~/|\*[[:space:]]*$|\.[[:space:]]*$)'
if [[ "${command}" =~ (^|[[:space:]])rm[[:space:]]+(-[rRfF]+|--recursive|--force)([[:space:]]+(-[rRfF]+|--recursive|--force))*[[:space:]]+${DANGEROUS_TARGET} ]]; then
    deny "rm with dangerous broad target: ${command}"
fi

if [[ "${command}" =~ (^|[[:space:]])git[[:space:]]+push([[:space:]]+[^|;&]*)?[[:space:]]+(--force|-f)([[:space:]]|$) ]]; then
    deny "git push --force: ${command}"
fi

if [[ "${command}" =~ (^|[[:space:]])gh[[:space:]]+pr[[:space:]]+merge([[:space:]]|$) ]]; then
    deny "gh pr merge (un-gated merge): ${command}"
fi

if [[ "${command}" =~ (^|[[:space:]])chmod[[:space:]]+(-R|--recursive)([[:space:]]|$) ]]; then
    deny "chmod -R recursive: ${command}"
fi

if [[ "${command}" =~ (curl|wget)[[:space:]][^|]*\|[[:space:]]*(sh|bash|zsh)([[:space:]]|$) ]]; then
    deny "network-fetched script piped into a shell: ${command}"
fi

cat <<'JSON'
{"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"allow","permissionDecisionReason":"dangerous-bash hook: no dangerous pattern matched"}}
JSON
exit 0
