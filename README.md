# claude-governance

A portable, installable **multi-agent governance harness** for Claude Code — role-scoped
file writes, governed subagent spawning, secrets / protected-dir / dangerous-bash denial,
and a role-scoped build-discipline gate. Extracted from a real research project so it can
be reused across projects and on any machine.

## What it enforces

| Hook (event) | What it does |
|---|---|
| `pretooluse_secrets_deny.py` (PreToolUse) | Universal: denies reads/writes of credential files (`.env`, `.secrets/**`, `*.token.json`). |
| `pretooluse_protected_dir_deny.py` (PreToolUse) | Universal: denies writes to a protected dir (default `.devcontainer/`). |
| `pretooluse_role_gate.py` (PreToolUse) | Role-scoped writes: Edit/Write/Bash writes checked against the active role's `allow_globs`/`deny_globs` (from `.harness/active-agent.json`). Gates redirects, `sed -i`, `tee`, `cp`/`mv`, `patch`, deletes, `git restore/checkout/rm`. |
| `pretooluse_spawn_gate.py` (PreToolUse) | DENIES `Agent`/`Task` spawns unless a role+brief is declared; DENIES `Workflow` outright (its concurrency can't be governed by the single-active-role model). |
| `pretooluse_dangerous_bash.sh` (PreToolUse) | Universal: denies `rm -rf` broad targets, `git push --force`, `gh pr merge`, `chmod -R`, `curl|wget … | sh`. |
| `posttooluse_python.sh` (PostToolUse) | Runs the project linter after edits (Python projects). |
| `subagent_stop_check.sh` (Stop/SubagentStop) | Build-discipline gate (`make check-fast`). **Role-scoped**: advisory for read-only roles (researcher/reviewer/approver/harness-auditor), **blocking** for code writers (builder/orchestrator). |

Every hook derives the **project root** from `CLAUDE_PROJECT_DIR` (set by Claude Code),
falling back to its own location — **no hardcoded paths**, so the same plugin governs
whatever project it's installed in, on any machine/OS.

## Two layers

- **The PLUGIN ships everything portable**: the hooks above **and** the governed-spawn
  tooling (`bin/spawn_subagent.sh` + `bin/_roles_parser.py`, put on PATH) **and** the
  build-discipline reference docs (`reference/`).
- **The ONLY per-project config** is the **role catalog** (`governance/AGENT_ROLES.md` —
  which folders each role may write). The bundled `governance-setup` skill writes just
  that one file; nothing else is copied into your project.

## Install

**"Global" = every project on the machine where you install it — NOT every machine.**
`~/.claude` is per-machine and does not sync, so install once on each machine you use
(container AND laptop).

### A. From the local folder — no GitHub needed (persistent)
This repo is self-marketplacing (`.claude-plugin/marketplace.json` + `plugin.json` at its
root). Add it as a marketplace by filesystem path, then install:
```
/plugin marketplace add /absolute/path/to/claude-governance
/plugin install claude-governance@claude-governance
```
(`/reload-plugins` to activate in the current session.) For a throwaway one-session test
instead: `claude --plugin-dir /absolute/path/to/claude-governance`.

### B. Cross-machine via GitHub
Push this repo to GitHub, then on **each** machine:
```
/plugin marketplace add <your-github-org>/<repo>
/plugin install claude-governance@claude-governance
```
Now it's active in every project on that machine.

> The agent that built this can create files but cannot run `/plugin install` for you —
> that's a user slash-command. Run the commands above yourself, once per machine. If the
> `/plugin` marketplace schema has changed, validate `.claude-plugin/marketplace.json`
> against the current docs.

## Per-project setup (one command + one edit)

In a project that has the plugin installed:
```
/governance-setup        # writes governance/AGENT_ROLES.md (the only per-project file)
```
Then edit `governance/AGENT_ROLES.md` so each role's `allow_globs` match the project's
layout, and add `.harness/` to `.gitignore`.

### The spawn protocol
```bash
spawn_subagent.sh <role> <brief-id>    # declare role+scope (plugin bin/, on PATH)
#   … spawn the Agent (its writes are now gated to that role's allow_globs) …
spawn_subagent.sh --clear              # back to orchestrator
```
`spawn_subagent.sh` finds the project via `CLAUDE_PROJECT_DIR` → git toplevel → cwd,
reads `governance/AGENT_ROLES.md`, and writes `.harness/active-agent.json`, which the
role-gate and spawn-gate read. (If the plugin's `bin/` isn't on your PATH, call
`"$CLAUDE_PLUGIN_ROOT"/bin/spawn_subagent.sh`.)

## Layout

```
.claude-plugin/   plugin.json + marketplace.json   (installable / self-marketplacing)
hooks/            hooks.json + the 7 enforcement hooks
bin/              spawn_subagent.sh + _roles_parser.py   (the role system, on PATH)
skills/           governance-setup/   (scaffolds the per-project role catalog)
reference/        BUILD_AGENT_DISCIPLINE.md, LOOP_TRAPS.md
```

## Known limitation (accepted residual)

The role-gate's write detection is command-name based (it gates `sed -i`, redirects,
`tee`, `cp`/`mv`/`patch`, deletes). It does **not** catch writes performed *inside* an
interpreter or formatter — e.g. `ruff format`, `ruff check --fix`, `python -c
'open(...,"w")'`. The mitigation is the role-scoped Stop-gate (read-only roles aren't
trapped into running such tools) plus the single-active-role discipline. A `SubagentStop`
out-of-scope-write reconciliation is a recommended future defense-in-depth.

## Provenance

Extracted 2026-06-09 from the Mean Reversion project's `harness/` (the enforcement-layer
changes were independently audited SOUND before extraction). The source project runs its
own copy; migrating it to *consume* this plugin is a clean follow-up best done at a fresh
session start (hot-reloading hook config mid-session is risky).
