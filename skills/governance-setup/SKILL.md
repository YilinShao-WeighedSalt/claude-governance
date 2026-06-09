---
name: governance-setup
description: Scaffold the per-project role list for the claude-governance harness — writes governance/AGENT_ROLES.md (the ONLY project-specific config) and ensures the .harness/ role-state dir is gitignored. Run once in a new project that has the claude-governance plugin installed. The enforcement hooks AND the spawn_subagent.sh role script ship in the plugin; this skill only lays down the role catalog you then tune. Triggers: "set up governance", "scaffold roles", "governance-setup".
---

# Governance harness — per-project setup (minimal)

The `claude-governance` PLUGIN provides everything portable: the enforcement hooks AND
the governed-spawn script (`spawn_subagent.sh` + roles parser, on PATH from the plugin's
`bin/`). The ONLY per-project config is the **role catalog** — which folders each role may
write — because that is the one thing that differs per project. This skill writes just that.

## What to do

1. **Write the role catalog**: copy `${CLAUDE_SKILL_DIR}/assets/AGENT_ROLES.md` to
   `governance/AGENT_ROLES.md` in the project (create `governance/` if needed).
2. **Tune it**: edit each role's `allow_globs` to the project's real layout (e.g. the
   `builder` role's `src/**`, `tests/**`). The common deny-list already protects
   `governance/**`, `.claude/**`, `.harness/**`, `harness/**`, etc.
3. **Ignore runtime state**: add `.harness/` to `.gitignore` — it is session role-state,
   created automatically by the spawn script, not source.

That is the whole setup. No scripts are copied into the project; they live in the plugin.

## Use it (after setup)

```bash
spawn_subagent.sh <role> <brief-id>    # declare role+scope (plugin bin/, on PATH)
#   … spawn the Agent (writes gated to that role's allow_globs) …
spawn_subagent.sh --clear              # back to orchestrator
```

`spawn_subagent.sh` locates this project via `CLAUDE_PROJECT_DIR` (else the git toplevel,
else cwd), reads `governance/AGENT_ROLES.md`, and writes `.harness/active-agent.json` —
which the plugin's role-gate and spawn-gate read. If your shell does not put the plugin's
`bin/` on PATH, invoke `"$CLAUDE_PLUGIN_ROOT"/bin/spawn_subagent.sh`.

Build-discipline and loop-trap reference docs are bundled in the plugin's `reference/`.
