#!/usr/bin/env python3
"""PreToolUse hook: govern subagent spawning so it cannot bypass the harness.

This is the structural fix for a real failure: the orchestrator spawned
subagents (via the Workflow tool, and could via the Agent tool) WITHOUT first
declaring a role+brief through harness/spawn_subagent.sh. The role-gate hook
only governs *writes after a role is declared* and fails OPEN when no
.harness/active-agent.json exists -- so an ungoverned fan-out sailed through.

This hook gates the *spawn action itself*:

- Workflow tool        -> always DENY. Workflow concurrency shares one
                          .harness/active-agent.json, so the single-active-role
                          role-gate cannot govern concurrent agents differently.
                          Spawn via spawn_subagent.sh + the Agent tool instead,
                          one role-scope at a time.
- Agent / Task spawn   -> DENY unless an active spawn (role + brief_id) is
                          declared in .harness/active-agent.json. Fails CLOSED
                          (the opposite of the write role-gate): a spawn must be
                          explicitly authorized, never assumed.

Every spawn attempt and its decision is appended to .harness/spawn-audit.log.
"""

from __future__ import annotations

import datetime
import json
import os
import sys
from pathlib import Path
from typing import Any

# Portable repo-root: CLAUDE_PROJECT_DIR (set by Claude Code) else this file's
# location (harness/hooks/<file>.py → parents[2]). No hardcoded absolute path.
_REPO_ROOT = Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path(__file__).resolve().parents[2])
_ACTIVE_AGENT_PATH = _REPO_ROOT / ".harness" / "active-agent.json"
_AUDIT_LOG = _REPO_ROOT / ".harness" / "spawn-audit.log"

# Tool names that spawn a subagent. Matched as a superset so the gate fires
# regardless of whether this environment names the tool "Agent" or "Task".
_AGENT_SPAWN_TOOLS = frozenset({"Agent", "Task"})
_WORKFLOW_TOOLS = frozenset({"Workflow"})

_DECLARE_HINT = (
    "Declare the spawn first: "
    "`bash harness/spawn_subagent.sh <role> <brief-id>` "
    "(roles: researcher, builder, reviewer, approver), then retry the Agent "
    "tool. Clear with `bash harness/spawn_subagent.sh --clear` when done."
)


def _audit(tool_name: str, decision: str, reason: str) -> None:
    try:
        _AUDIT_LOG.parent.mkdir(parents=True, exist_ok=True)
        stamp = datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds")
        line = f"{stamp}\ttool={tool_name}\tdecision={decision}\treason={reason}\n"
        with open(_AUDIT_LOG, "a") as fh:
            fh.write(line)
    except OSError as e:  # never let audit failure crash the gate
        print(f"[spawn-gate] audit write failed: {e}", file=sys.stderr)


def _active_spawn_summary() -> tuple[bool, str]:
    """Return (has_valid_spawn, human_summary)."""
    if not _ACTIVE_AGENT_PATH.exists():
        return False, "no active-agent.json"
    try:
        data = json.loads(_ACTIVE_AGENT_PATH.read_text())
    except (json.JSONDecodeError, OSError) as e:
        return False, f"unreadable active-agent.json ({e})"
    if not isinstance(data, dict):
        return False, "active-agent.json is not an object"
    spawns = data.get("spawns")
    if not isinstance(spawns, list) or not spawns:
        return False, "no declared spawns (orchestrator baseline)"
    last = spawns[-1]
    if not isinstance(last, dict):
        return False, "malformed spawn entry"
    role = last.get("role")
    role_name = role.get("name") if isinstance(role, dict) else None
    brief_id = last.get("brief_id")
    if not role_name or not brief_id:
        return False, "spawn entry missing role name or brief_id"
    return True, f"role={role_name} brief={brief_id}"


def _emit(allowed: bool, tool_name: str, reason: str) -> int:
    decision = "allow" if allowed else "deny"
    _audit(tool_name, decision, reason)
    payload: dict[str, Any] = {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": decision,
            "permissionDecisionReason": reason,
        }
    }
    json.dump(payload, sys.stdout)
    sys.stdout.write("\n")
    if not allowed:
        print(f"[spawn-gate] DENY: {reason}", file=sys.stderr)
        return 2
    return 0


def main() -> int:
    raw = sys.stdin.read()
    try:
        event: dict[str, Any] = json.loads(raw) if raw.strip() else {}
    except json.JSONDecodeError as e:
        print(f"[spawn-gate] could not parse hook event: {e}", file=sys.stderr)
        return 0

    tool_name = event.get("tool_name", "")

    if tool_name in _WORKFLOW_TOOLS:
        return _emit(
            False,
            tool_name,
            "Workflow tool is disabled in this project: its concurrency cannot "
            "be governed by the single-active-role harness. " + _DECLARE_HINT,
        )

    if tool_name in _AGENT_SPAWN_TOOLS:
        has_spawn, summary = _active_spawn_summary()
        if has_spawn:
            return _emit(True, tool_name, f"governed spawn ({summary})")
        return _emit(
            False,
            tool_name,
            f"ungoverned spawn blocked ({summary}). " + _DECLARE_HINT,
        )

    return _emit(True, tool_name, "not a spawn tool")


if __name__ == "__main__":
    sys.exit(main())
