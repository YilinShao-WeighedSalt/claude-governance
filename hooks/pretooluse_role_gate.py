#!/usr/bin/env python3
"""PreToolUse hook: role-based file-write access control.

Reads .harness/active-agent.json to determine the active role's allow/deny globs.
Only gates write tools (Edit, Write, MultiEdit, NotebookEdit, Bash).

Behaviors:
- Orchestrator with unrestricted: true passes everything.
- No active-agent file -> fail open (allow).
- Malformed active-agent file -> fail open (allow).
- For file tools: checks path against role's allow_globs and deny_globs.
- For Bash: tokenizes command, identifies write operators, checks output paths.
- deny_globs take precedence over allow_globs.
"""

from __future__ import annotations

import fcntl
import fnmatch
import json
import os
import re
import shlex
import sys
from pathlib import Path
from typing import Any

# Repo root derived from THIS file's location (harness/hooks/<file>.py → parents[2]),
# so the hook is portable: it works at any absolute path / on any machine, with no
# hardcoded `/workspaces/...`. CLAUDE_PROJECT_DIR (set by Claude Code) takes precedence
# so the SAME script also works when shipped from a plugin dir outside the project.
_REPO_ROOT = Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path(__file__).resolve().parents[2])
_ACTIVE_AGENT_PATH = _REPO_ROOT / ".harness" / "active-agent.json"
_LOCK_PATH = _REPO_ROOT / ".harness" / "active-agent.json.lock"
_ROLES_FILE = _REPO_ROOT / "governance" / "AGENT_ROLES.md"

_COMMON_DENY: list[str] = [
    "governance/**",
    "harness/**",
    ".claude/**",
    ".harness/**",
    "progress.md",
    "approvals/**",
    "submissions/**",
]

_WRITE_COMMANDS = frozenset(
    {
        "cp",
        "mv",
        "install",
        "mkdir",
        "touch",
        "ln",
        "tee",
        "dd",
        "patch",
        "sed",
        "truncate",
    }
)

# A shell redirect operator as a SHLEX TOKEN: optional fd (digits) or '&', then
# '>' or '>>', then an optionally-glued target. Matching tokens (not the raw
# command) is what makes quoting and heredocs safe: a '>' inside a quoted arg
# (e.g. a commit trailer "<noreply@x>") or a heredoc body (e.g. "->") never
# appears as a standalone redirect token, so it is correctly ignored — while a
# genuinely quoted redirect TARGET ('> "governance/x"') is still caught because
# shlex emits it as the next token with quotes stripped.
_REDIRECT_TOKEN = re.compile(r"^(?:\d*|&)?>>?(?P<tgt>.*)$")
# Targets we cannot statically resolve to a concrete repo path (shell expansion /
# globs) are skipped — gating an unresolved path is a false positive.
_UNRESOLVABLE_CHARS = ("$", "`", "*", "?", "{", "~")


def _read_active_agent() -> dict[str, Any] | None:
    if not _ACTIVE_AGENT_PATH.exists():
        return None
    try:
        lock_path = _LOCK_PATH
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        with open(lock_path, "a+") as lockf:
            fcntl.flock(lockf, fcntl.LOCK_SH)
            try:
                data = json.loads(_ACTIVE_AGENT_PATH.read_text())
                return data if isinstance(data, dict) else None
            finally:
                fcntl.flock(lockf, fcntl.LOCK_UN)
    except (json.JSONDecodeError, OSError) as e:
        print(f"[role-gate] could not read active-agent: {e}", file=sys.stderr)
        return None


def _get_active_role(agent_data: dict[str, Any]) -> dict[str, Any] | None:
    # An active spawn (builder/researcher/etc.) takes PRECEDENCE over the
    # top-level role. spawn_subagent.sh always writes a top-level
    # role=orchestrator, so checking it first would mask every spawned role
    # and the gate would never enforce a non-orchestrator scope.
    spawns = agent_data.get("spawns")
    if isinstance(spawns, list) and spawns:
        last = spawns[-1]
        if isinstance(last, dict) and "role" in last:
            r = last["role"]
            return r if isinstance(r, dict) else None
    role = agent_data.get("role")
    if isinstance(role, dict):
        return role
    return None


def _glob_match_repo(path: str, pattern: str) -> bool:
    abs_pattern = str(_REPO_ROOT / pattern)
    if "**" in abs_pattern:
        if abs_pattern.endswith("/**"):
            prefix = abs_pattern[: -len("/**")]
            return path == prefix or path.startswith(prefix + "/")
        rx = (
            re.escape(abs_pattern)
            .replace(r"\*\*", ".*")
            .replace(r"\*", "[^/]*")
            .replace(r"\?", ".")
        )
        return re.fullmatch(rx, path) is not None
    return fnmatch.fnmatch(path, abs_pattern)


def _check_path_access(path: str, role: dict[str, Any]) -> str | None:
    if role.get("unrestricted"):
        return None

    role_name = role.get("name", "unknown")
    deny_globs = role.get("deny_globs", [])
    if not isinstance(deny_globs, list):
        deny_globs = []
    allow_globs = role.get("allow_globs", [])
    if not isinstance(allow_globs, list):
        allow_globs = []

    # Precedence:
    # 1. The role's OWN deny_globs are absolute (a role never writes what its
    #    brief explicitly forbids).
    for pat in deny_globs:
        if _glob_match_repo(path, pat):
            return f"role '{role_name}' denied by glob '{pat}'"

    if not allow_globs:
        return f"role '{role_name}' has empty allow_globs and is not unrestricted"

    # 2. The role's EXPLICIT allow_globs override the GENERIC common deny-list.
    #    The common deny-list (governance/**, harness/**, approvals/**, …) exists
    #    to keep roles OUT of areas they were not granted; a role that was
    #    specifically granted such a path may write it. This is what lets the
    #    approver write `approvals/**` (which is in _COMMON_DENY precisely to keep
    #    every OTHER role out of it). Only the approver's allow set intersects the
    #    common-deny, so nothing else is loosened.
    for pat in allow_globs:
        if _glob_match_repo(path, pat):
            return None

    # 3. The common deny-list applies to anything not explicitly allowed above.
    for pat in _COMMON_DENY:
        if _glob_match_repo(path, pat):
            return f"role '{role_name}' denied by common-deny glob '{pat}'"

    # 4. Not in allow_globs.
    return f"role '{role_name}' not allowed to write '{path}' (no matching allow_glob)"


def _redirect_targets(tokens: list[str]) -> list[str]:
    """Extract redirect targets from shlex tokens (quote/heredoc-safe)."""
    out: list[str] = []
    i = 0
    n = len(tokens)
    while i < n:
        m = _REDIRECT_TOKEN.match(tokens[i])
        if m is not None:
            target = m.group("tgt")
            if not target and i + 1 < n:
                i += 1
                target = tokens[i]
            if (
                target
                and not target.startswith("&")
                and not any(c in target for c in _UNRESOLVABLE_CHARS)
            ):
                if not target.startswith("/"):
                    target = str(_REPO_ROOT / target)
                out.append(target)
        i += 1
    return out


def _extract_bash_write_paths(command: str) -> list[str]:
    paths: list[str] = []

    try:
        tokens = shlex.split(command, posix=True)
    except ValueError:
        # Unparseable (e.g. unbalanced quotes). The cp/mv/tee/sed/patch scan and
        # the redirect scan both need tokens; with none, fail open (other hooks —
        # secrets-deny, protected-dir-deny — still apply independently).
        return paths

    paths.extend(_redirect_targets(tokens))

    i = 0
    while i < len(tokens):
        tok = tokens[i]
        base = Path(tok).name

        if base == "tee":
            for j in range(i + 1, len(tokens)):
                t = tokens[j]
                if t.startswith("-"):
                    continue
                p = t if t.startswith("/") else str(_REPO_ROOT / t)
                paths.append(p)
            break

        if base in ("cp", "mv", "install"):
            non_flag = [t for t in tokens[i + 1 :] if not t.startswith("-")]
            if len(non_flag) >= 2:
                dest = non_flag[-1]
                if not dest.startswith("/"):
                    dest = str(_REPO_ROOT / dest)
                paths.append(dest)
            break

        if base == "sed" and "-i" in tokens[i : i + 4]:
            for t in tokens[i + 1 :]:
                if not t.startswith("-") and not t.startswith("s/") and not t.startswith("'"):
                    p = t if t.startswith("/") else str(_REPO_ROOT / t)
                    paths.append(p)
            break

        if base == "patch":
            for j in range(i + 1, len(tokens)):
                t = tokens[j]
                if not t.startswith("-"):
                    p = t if t.startswith("/") else str(_REPO_ROOT / t)
                    paths.append(p)
                    break
            break

        i += 1

    return paths


_DELETE_COMMANDS = frozenset({"rm", "rmdir", "unlink", "shred"})
_SHELL_OP_CHARS = ";()<>|&"
# Wrappers that don't change the effective command — unwrap so `command rm gov/x`
# / `env A=b rm gov/x` are still seen as a delete of gov/x.
_CMD_PREFIXES = frozenset({"command", "exec", "builtin", "env"})


def _is_operator(tok: str) -> bool:
    """True if a token is a shell control operator (';', '&&', '|', '>>', …)."""
    return tok != "" and all(c in _SHELL_OP_CHARS for c in tok)


def _command_segments(command: str) -> list[list[str]]:
    """Quote-aware tokenization that emits shell operators as their OWN tokens,
    split into simple-command segments at those operators AND at newlines.

    Uses ``shlex.shlex(punctuation_chars=…)`` (NOT bare ``shlex.split``, which
    leaves a ';' glued to the preceding word so a chained ``ls; rm gov/x`` hides
    the second command). NEWLINES also separate commands — and shlex treats a
    newline as ordinary whitespace, so a multi-line ``ls\\nrm gov/x`` would
    collapse into one segment and hide the ``rm``. We therefore split the raw
    command on newlines first, then tokenize each line. Quotes are respected
    within a line, so a ';'/'<>' inside a quoted arg never splits; a quoted
    newline splits the line and the resulting unbalanced-quote fragments fail
    tokenization and are skipped (fail-open there is safe — such a fragment is
    quoted text, not an executable delete command).
    """
    segs: list[list[str]] = []
    for line in command.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if not line.strip():
            continue
        lexer = shlex.shlex(line, posix=True, punctuation_chars=_SHELL_OP_CHARS)
        lexer.whitespace_split = True
        try:
            tokens = list(lexer)
        except ValueError:
            continue
        cur: list[str] = []
        for tok in tokens:
            if _is_operator(tok):
                if cur:
                    segs.append(cur)
                    cur = []
            else:
                cur.append(tok)
        if cur:
            segs.append(cur)
    return segs


def _resolve_path_token(tok: str) -> str | None:
    """Repo-resolve a path token, or None if it is a flag / shell-unresolvable."""
    if not tok or tok.startswith("-") or tok.startswith("&"):
        return None
    if any(c in tok for c in _UNRESOLVABLE_CHARS):
        return None
    return tok if tok.startswith("/") else str(_REPO_ROOT / tok)


def _extract_bash_delete_paths(command: str) -> list[str]:
    """Paths a command would DELETE or destructively revert.

    Deletion is a modification a restricted role must not perform on a path it
    may not write: rm/rmdir/unlink/shred targets, ``mv`` sources (the source is
    removed from its location), and ``git checkout -- <path>`` / ``git restore``
    (these overwrite the working-tree file). Additive to (independent of) the
    write-path scan — leaves the verified write detection untouched.
    """
    raw: list[str] = []
    for seg in _command_segments(command):
        # Unwrap wrapper prefixes (command/exec/builtin/env), skipping any
        # env VAR=val assignments and flags so the real command surfaces.
        while seg and Path(seg[0]).name in _CMD_PREFIXES:
            seg = seg[1:]
            while seg and ("=" in seg[0] or seg[0].startswith("-")):
                seg = seg[1:]
        if not seg:
            continue
        base = Path(seg[0]).name
        args = seg[1:]
        non_flag = [a for a in args if not a.startswith("-")]
        if base in _DELETE_COMMANDS:
            raw.extend(non_flag)
        elif base == "mv" and len(non_flag) >= 2:
            raw.extend(non_flag[:-1])  # sources are removed from their location
        elif base == "git" and args:
            if args[0] == "rm":
                raw.extend(a for a in args[1:] if not a.startswith("-"))
            elif args[0] == "restore":
                rest = args[1:]
                if "--" in rest:
                    raw.extend(rest[rest.index("--") + 1 :])
                else:
                    raw.extend(a for a in rest if not a.startswith("-"))
            elif args[0] == "checkout" and "--" in args:
                # Only the explicit pathspec form reverts files; a bare
                # `git checkout <ref>` is a branch switch and is left alone.
                raw.extend(args[args.index("--") + 1 :])
    resolved = [_resolve_path_token(a) for a in raw]
    return [p for p in resolved if p is not None]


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
        print(f"[role-gate] DENY: {reason}", file=sys.stderr)
        return 2
    return 0


def main() -> int:
    raw = sys.stdin.read()
    try:
        event: dict[str, Any] = json.loads(raw) if raw.strip() else {}
    except json.JSONDecodeError as e:
        print(f"[role-gate] could not parse hook event: {e}", file=sys.stderr)
        return 0

    tool_name = event.get("tool_name", "")
    tool_input = event.get("tool_input", {}) or {}

    agent_data = _read_active_agent()
    if agent_data is None:
        return _emit(True, "role-gate: no active-agent file, fail open")

    role = _get_active_role(agent_data)
    if role is None:
        return _emit(True, "role-gate: no role in active-agent, fail open")

    if role.get("unrestricted"):
        return _emit(True, f"role-gate: role '{role.get('name', '?')}' is unrestricted")

    if tool_name in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
        path = tool_input.get("file_path") or tool_input.get("notebook_path") or ""
        if not path:
            return _emit(True, f"role-gate: {tool_name} with no file_path")
        denial = _check_path_access(path, role)
        if denial:
            return _emit(False, f"{tool_name} blocked: {denial}")
        return _emit(True, f"role-gate: {tool_name} allowed for role '{role.get('name')}'")

    if tool_name == "Bash":
        command = tool_input.get("command", "") or ""
        if not command:
            return _emit(True, "role-gate: empty Bash command")
        # /dev/* are harmless pseudo-devices (e.g. >/dev/null, 2>/dev/null).
        # Governing them as repo writes is a false positive (LOOP_TRAPS:
        # hook-protocol-mismatch) that blocks ordinary builder commands.
        write_paths = [
            wp for wp in _extract_bash_write_paths(command) if not wp.startswith("/dev/")
        ]
        for wp in write_paths:
            denial = _check_path_access(wp, role)
            if denial:
                return _emit(False, f"Bash write to '{wp}' blocked: {denial}")
        # Deletion / destructive revert is a modification too — a restricted role
        # must not rm/mv-away/checkout-revert a path it may not write (e.g. a
        # builder deleting the enforcement hooks or governance/).
        for dp in _extract_bash_delete_paths(command):
            if dp.startswith("/dev/"):
                continue
            denial = _check_path_access(dp, role)
            if denial:
                return _emit(False, f"Bash delete/revert of '{dp}' blocked: {denial}")
        return _emit(True, f"role-gate: Bash allowed for role '{role.get('name')}'")

    return _emit(True, f"role-gate: {tool_name} not gated")


if __name__ == "__main__":
    sys.exit(main())
