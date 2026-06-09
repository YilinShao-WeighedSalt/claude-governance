#!/usr/bin/env python3
"""Parse governance/AGENT_ROLES.md for role definitions.

Finds all fenced blocks with info string `agent-role` and `agent-role-common-deny`,
parses each as YAML-like key: value blocks, indexes by name.

Subcommands:
  --list              Print all role names, one per line.
  --validate          Validate all roles and print errors.
  --get ROLE          Print role JSON for ROLE.
  --list-spawns       List active spawns from .harness/active-agent.json.
  --add-spawn ROLE ID Add a spawn entry to active-agent.json.
  --clear-spawn ID    Remove a spawn entry by ID.
  --clear             Clear all spawns, set role to orchestrator.
"""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

# Portable repo-root: CLAUDE_PROJECT_DIR (set by Claude Code) else this file's
# location (scripts/<file>.py → parents[1]). No hardcoded absolute path.
_REPO_ROOT = Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path(__file__).resolve().parents[1])
_ROLES_FILE = _REPO_ROOT / "governance" / "AGENT_ROLES.md"
_ACTIVE_AGENT = _REPO_ROOT / ".harness" / "active-agent.json"
_LOCK = _REPO_ROOT / ".harness" / "active-agent.json.lock"


def _parse_yaml_block(text: str) -> dict[str, Any]:
    result: dict[str, Any] = {}
    current_key: str | None = None
    current_list: list[str] | None = None

    for line in text.strip().splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue

        list_match = re.match(r'^-\s+"(.+)"$', stripped) or re.match(r"^-\s+'(.+)'$", stripped)
        if list_match and current_key is not None:
            if current_list is None:
                current_list = []
            current_list.append(list_match.group(1))
            result[current_key] = current_list
            continue

        list_bare = re.match(r"^-\s+(.+)$", stripped)
        if list_bare and current_key is not None and current_list is not None:
            current_list.append(list_bare.group(1))
            result[current_key] = current_list
            continue

        kv = re.match(r'^(\w+):\s*"(.+)"$', stripped) or re.match(r"^(\w+):\s*'(.+)'$", stripped)
        if kv:
            if current_list is not None:
                current_list = None
            current_key = kv.group(1)
            result[current_key] = kv.group(2)
            continue

        kv_bare = re.match(r"^(\w+):\s*(.+)$", stripped)
        if kv_bare:
            val = kv_bare.group(2).strip()
            if current_list is not None:
                current_list = None
            current_key = kv_bare.group(1)
            if val in ("true", "True"):
                result[current_key] = True
            elif val in ("false", "False"):
                result[current_key] = False
            elif val == "[]":
                result[current_key] = []
                current_list = []
            elif val == "":
                current_list = []
                result[current_key] = current_list
            else:
                result[current_key] = val
            continue

        kv_empty = re.match(r"^(\w+):\s*$", stripped)
        if kv_empty:
            if current_list is not None:
                current_list = None
            current_key = kv_empty.group(1)
            current_list = []
            result[current_key] = current_list

    return result


def parse_roles(roles_file: Path | None = None) -> tuple[dict[str, dict[str, Any]], list[str]]:
    path = roles_file or _ROLES_FILE
    content = path.read_text()

    common_deny: list[str] = []
    common_blocks = re.findall(r"```agent-role-common-deny\n(.*?)```", content, re.DOTALL)
    for block in common_blocks:
        parsed = _parse_yaml_block(block)
        deny = parsed.get("deny_globs", [])
        if isinstance(deny, list):
            common_deny.extend(deny)

    roles: dict[str, dict[str, Any]] = {}
    errors: list[str] = []

    role_blocks = re.findall(r"```agent-role\n(.*?)```", content, re.DOTALL)
    for block in role_blocks:
        parsed = _parse_yaml_block(block)
        name = parsed.get("name")
        if not name:
            errors.append(f"Role block missing 'name': {block[:80]}")
            continue
        if name in roles:
            errors.append(f"Duplicate role name: {name}")
            continue

        if not parsed.get("unrestricted"):
            existing_deny = parsed.get("deny_globs", [])
            if not isinstance(existing_deny, list):
                existing_deny = []
            merged = list(set(existing_deny + common_deny))
            parsed["deny_globs"] = merged

        roles[name] = parsed

    return roles, errors


def _read_active_agent() -> dict[str, Any]:
    if not _ACTIVE_AGENT.exists():
        return {}
    _LOCK.parent.mkdir(parents=True, exist_ok=True)
    with open(_LOCK, "a+") as lockf:
        fcntl.flock(lockf, fcntl.LOCK_SH)
        try:
            return json.loads(_ACTIVE_AGENT.read_text())
        except (json.JSONDecodeError, OSError):
            return {}
        finally:
            fcntl.flock(lockf, fcntl.LOCK_UN)


def _write_active_agent(data: dict[str, Any]) -> None:
    _LOCK.parent.mkdir(parents=True, exist_ok=True)
    _ACTIVE_AGENT.parent.mkdir(parents=True, exist_ok=True)
    with open(_LOCK, "a+") as lockf:
        fcntl.flock(lockf, fcntl.LOCK_EX)
        try:
            _ACTIVE_AGENT.write_text(json.dumps(data, indent=2) + "\n")
        finally:
            fcntl.flock(lockf, fcntl.LOCK_UN)


def cmd_list() -> int:
    roles, _ = parse_roles()
    for name in sorted(roles):
        print(name)
    return 0


def cmd_validate() -> int:
    roles, errors = parse_roles()
    if errors:
        for e in errors:
            print(f"ERROR: {e}", file=sys.stderr)
        return 1
    required = {"name", "purpose", "allow_globs", "deny_globs", "expected_deliverable"}
    for name, role in roles.items():
        missing = required - set(role.keys())
        if missing and not role.get("unrestricted"):
            for m in missing:
                print(f"WARNING: role '{name}' missing field '{m}'", file=sys.stderr)
    print(f"OK: {len(roles)} roles parsed")
    return 0


def cmd_get(role_name: str) -> int:
    roles, _ = parse_roles()
    if role_name not in roles:
        print(f"Unknown role: {role_name}", file=sys.stderr)
        return 1
    print(json.dumps(roles[role_name], indent=2))
    return 0


def cmd_list_spawns() -> int:
    data = _read_active_agent()
    spawns = data.get("spawns", [])
    if not spawns:
        print("No active spawns.")
        return 0
    for s in spawns:
        sid = s.get("spawn_id", "?")
        rname = s.get("role", {}).get("name", "?")
        bid = s.get("brief_id", "?")
        print(f"{sid}\t{rname}\t{bid}")
    return 0


def cmd_add_spawn(role_name: str, brief_id: str, spawn_id: str | None) -> int:
    roles, _ = parse_roles()
    if role_name not in roles:
        print(f"Unknown role: {role_name}", file=sys.stderr)
        return 1

    if spawn_id is None:
        import secrets as _secrets

        spawn_id = f"{role_name}-{_secrets.token_hex(4)}"

    data = _read_active_agent()
    spawns = data.get("spawns", [])

    spawns.append(
        {
            "spawn_id": spawn_id,
            "role": roles[role_name],
            "brief_id": brief_id,
        }
    )
    data["spawns"] = spawns
    _write_active_agent(data)
    print(spawn_id)
    return 0


def cmd_clear_spawn(spawn_id: str) -> int:
    data = _read_active_agent()
    spawns = data.get("spawns", [])
    data["spawns"] = [s for s in spawns if s.get("spawn_id") != spawn_id]
    _write_active_agent(data)
    return 0


def cmd_clear() -> int:
    roles, _ = parse_roles()
    orch = roles.get("orchestrator", {"name": "orchestrator", "unrestricted": True})
    data = {"role": orch, "spawns": []}
    _write_active_agent(data)
    print("Cleared. Active role: orchestrator")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Parse AGENT_ROLES.md")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--list", action="store_true")
    group.add_argument("--validate", action="store_true")
    group.add_argument("--get", metavar="ROLE")
    group.add_argument("--list-spawns", action="store_true")
    group.add_argument("--add-spawn", nargs=2, metavar=("ROLE", "BRIEF_ID"))
    group.add_argument("--clear-spawn", metavar="SPAWN_ID")
    group.add_argument("--clear", action="store_true")
    parser.add_argument("--spawn-id", help="Explicit spawn ID for --add-spawn")

    args = parser.parse_args()

    if args.list:
        return cmd_list()
    elif args.validate:
        return cmd_validate()
    elif args.get:
        return cmd_get(args.get)
    elif args.list_spawns:
        return cmd_list_spawns()
    elif args.add_spawn:
        return cmd_add_spawn(args.add_spawn[0], args.add_spawn[1], args.spawn_id)
    elif args.clear_spawn:
        return cmd_clear_spawn(args.clear_spawn)
    elif args.clear:
        return cmd_clear()

    return 0


if __name__ == "__main__":
    sys.exit(main())
