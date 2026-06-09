#!/usr/bin/env bash
# spawn_subagent.sh — the ONLY sanctioned writer of .harness/active-agent.json.
#
# Shipped in the claude-governance plugin's bin/ (added to PATH), so you invoke it
# as `spawn_subagent.sh <role> <brief-id>` from any project that has the plugin
# installed and a governance/AGENT_ROLES.md (scaffold it with /governance-setup).
#
# Usage:
#   spawn_subagent.sh <role> <brief-id>           Single-spawn (clears, adds one)
#   spawn_subagent.sh --add <role> <brief-id>     Append a spawn
#   spawn_subagent.sh --clear-spawn <spawn-id>    Remove one spawn
#   spawn_subagent.sh --clear                     Clear all, set orchestrator
#   spawn_subagent.sh --list-spawns               List active spawns
#   spawn_subagent.sh --list-roles                List available roles
#   spawn_subagent.sh --validate-roles            Validate role definitions
#
# Options:
#   --spawn-id ID    Explicit spawn ID (default: <role>-<8-hex-random>)
#   --force          Overwrite existing non-orchestrator role

set -euo pipefail

# This script and the roles parser live TOGETHER (plugin bin/ on PATH, or a project's
# harness/). SCRIPT_DIR finds the parser beside this script. PROJECT_ROOT is the
# CONSUMING project — CLAUDE_PROJECT_DIR if Claude Code set it, else the git toplevel,
# else $PWD — where governance/AGENT_ROLES.md lives and .harness/ is written. We export
# CLAUDE_PROJECT_DIR so the parser AND the plugin's hooks all resolve the same project.
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PARSER="${SCRIPT_DIR}/_roles_parser.py"
PROJECT_ROOT="${CLAUDE_PROJECT_DIR:-$(git rev-parse --show-toplevel 2>/dev/null || pwd)}"
export CLAUDE_PROJECT_DIR="${PROJECT_ROOT}"

mkdir -p "${PROJECT_ROOT}/.harness"

if [[ $# -eq 0 ]]; then
    echo "Usage: spawn_subagent.sh [--add|--clear|--clear-spawn|--list-spawns|--list-roles|--validate-roles] <args>" >&2
    exit 1
fi

case "$1" in
    --list-roles)
        python3 "${PARSER}" --list
        ;;
    --validate-roles)
        python3 "${PARSER}" --validate
        ;;
    --list-spawns)
        python3 "${PARSER}" --list-spawns
        ;;
    --clear)
        python3 "${PARSER}" --clear
        ;;
    --clear-spawn)
        if [[ $# -lt 2 ]]; then
            echo "Usage: spawn_subagent.sh --clear-spawn <spawn-id>" >&2
            exit 1
        fi
        python3 "${PARSER}" --clear-spawn "$2"
        ;;
    --add)
        if [[ $# -lt 3 ]]; then
            echo "Usage: spawn_subagent.sh --add <role> <brief-id> [--spawn-id ID]" >&2
            exit 1
        fi
        ROLE="$2"
        BRIEF_ID="$3"
        shift 3
        SPAWN_ID_ARG=""
        while [[ $# -gt 0 ]]; do
            case "$1" in
                --spawn-id) SPAWN_ID_ARG="--spawn-id $2"; shift 2 ;;
                *) shift ;;
            esac
        done
        python3 "${PARSER}" --add-spawn "${ROLE}" "${BRIEF_ID}" ${SPAWN_ID_ARG}
        ;;
    --*)
        echo "Unknown option: $1" >&2
        exit 1
        ;;
    *)
        # Single-spawn mode: clear then add
        if [[ $# -lt 2 ]]; then
            echo "Usage: spawn_subagent.sh <role> <brief-id>" >&2
            exit 1
        fi
        ROLE="$1"
        BRIEF_ID="$2"
        shift 2
        SPAWN_ID_ARG=""
        FORCE=""
        while [[ $# -gt 0 ]]; do
            case "$1" in
                --spawn-id) SPAWN_ID_ARG="--spawn-id $2"; shift 2 ;;
                --force) FORCE="yes"; shift ;;
                *) shift ;;
            esac
        done
        python3 "${PARSER}" --clear
        python3 "${PARSER}" --add-spawn "${ROLE}" "${BRIEF_ID}" ${SPAWN_ID_ARG}
        ;;
esac
