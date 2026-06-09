#!/usr/bin/env python3
"""PreToolUse hook: deny reads/writes of .devcontainer/ for ALL roles.

Universal — does NOT consult .harness/active-agent.json.
The user manages .devcontainer/ outside Claude.
"""

from __future__ import annotations

import fnmatch
import json
import os
import shlex
import sys
from pathlib import Path
from typing import Any

# Portable repo-root: CLAUDE_PROJECT_DIR (set by Claude Code) else this file's
# location (harness/hooks/<file>.py → parents[2]). No hardcoded absolute path.
_REPO_ROOT = Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path(__file__).resolve().parents[2])

# --- ADAPT THESE TO YOUR PROJECT (the WHICH-dir config; repo-root prefix derived above) ---

_PROTECTED_DIR = str(_REPO_ROOT / ".devcontainer")
_PROTECTED_BASENAME = ".devcontainer"

# --- END ADAPT ---

_EXACT_DENY: frozenset[str] = frozenset({_PROTECTED_DIR})
_GLOB_DENY: tuple[str, ...] = (f"{_PROTECTED_DIR}/**",)


def _glob_match(path: str, pattern: str) -> bool:
    if "**" in pattern:
        if pattern.endswith("/**"):
            prefix = pattern[: -len("/**")]
            return path == prefix or path.startswith(prefix + "/")
        import re

        rx = re.escape(pattern).replace(r"\*\*", ".*").replace(r"\*", "[^/]*").replace(r"\?", ".")
        return re.fullmatch(rx, path) is not None
    return fnmatch.fnmatch(path, pattern)


def _path_in_denylist(path: str) -> str | None:
    if not path:
        return None
    p = path.rstrip("/")
    if p in _EXACT_DENY:
        return f"exact match: {p}"
    for pat in _GLOB_DENY:
        if _glob_match(p, pat):
            return f"matches deny glob {pat!r}"
    base = Path(p).name
    if base == _PROTECTED_BASENAME:
        return f"basename matches protected directory: {base}"
    return None


def _scan_bash_command(command: str) -> str | None:
    try:
        tokens = shlex.split(command, posix=True)
    except ValueError:
        for needle in _EXACT_DENY:
            if needle in command:
                return f"shlex-failed; literal substring match: {needle}"
        for pat in _GLOB_DENY:
            stem = pat.replace("**", "").replace("*", "").rstrip("/")
            if stem and stem in command:
                return f"shlex-failed; literal substring match: {stem}"
        for needle in (_PROTECTED_DIR, f"{_PROTECTED_BASENAME}/"):
            if needle in command:
                return f"shlex-failed; literal substring match: {needle}"
        return None
    for tok in tokens:
        rule = _path_in_denylist(tok)
        if rule is not None:
            return f"token {tok!r}: {rule}"
    return None


def _emit(allowed: bool, reason: str) -> int:
    decision = "allow" if allowed else "deny"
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
        print(f"[protected-dir-deny] DENY: {reason}", file=sys.stderr)
        return 2
    return 0


def main() -> int:
    raw = sys.stdin.read()
    try:
        event: dict[str, Any] = json.loads(raw) if raw.strip() else {}
    except json.JSONDecodeError as e:
        print(f"[protected-dir-deny] could not parse hook event: {e}", file=sys.stderr)
        return 0

    tool_name = event.get("tool_name", "")
    tool_input = event.get("tool_input", {}) or {}

    if tool_name in ("Read", "Edit", "Write", "MultiEdit", "NotebookEdit"):
        path = tool_input.get("file_path") or tool_input.get("notebook_path") or ""
        if not path:
            return _emit(True, f"protected-dir-deny: {tool_name} with no file_path")
        rule = _path_in_denylist(path)
        if rule is not None:
            return _emit(False, f"{tool_name} of protected path {path!r}: {rule}")
        return _emit(True, f"protected-dir-deny: {tool_name} path not in deny-list")

    if tool_name == "Bash":
        command = tool_input.get("command", "") or ""
        if not command:
            return _emit(True, "protected-dir-deny: empty Bash command")
        rule = _scan_bash_command(command)
        if rule is not None:
            return _emit(False, f"Bash command references protected path: {rule}")
        return _emit(True, "protected-dir-deny: no protected path in command")

    return _emit(True, f"protected-dir-deny: {tool_name} not gated")


if __name__ == "__main__":
    sys.exit(main())
