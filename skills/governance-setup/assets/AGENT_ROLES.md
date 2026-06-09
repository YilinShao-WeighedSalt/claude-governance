# Agent Roles Catalog

This catalog is **load-bearing in two ways**: (a) every agent reads it as
inferential guidance for what their brief permits and forbids, and (b)
`harness/spawn_subagent.sh` parses it deterministically to write
`.harness/active-agent.json` before the orchestrator spawns a subagent.

Each role is encoded as a fenced YAML block with the language tag `agent-role`.

The schema for each role:

| Key | Type | Required | Notes |
|---|---|---|---|
| `name` | string | yes | Unique role identifier. |
| `purpose` | string | yes | One-line description. |
| `allow_globs` | list[string] | yes | Repo-relative globs the role may write to. |
| `deny_globs` | list[string] | yes | Globs the role may NOT write to. Hard-deny. |
| `unrestricted` | bool | no | Default false. Only orchestrator gets true. |
| `expected_deliverable` | string | yes | What the role produces. |
| `retired` | bool | no | Default false. Kept for historical record. |

---

## Common deny-list (applied to every non-orchestrator role)

```agent-role-common-deny
deny_globs:
  - "governance/**"
  - "harness/**"
  - ".claude/**"
  - ".harness/**"
  - "progress.md"
  - "approvals/**"
  - "submissions/**"
```

---

## Roles

### orchestrator

```agent-role
name: orchestrator
purpose: "Drives the workflow, spawns subagents, owns the gate-submission process."
unrestricted: true
allow_globs: []
deny_globs: []
expected_deliverable: "Per-gate progress and submission packets."
```

### approver

```agent-role
name: approver
purpose: "Reviews gate submissions and writes verdicts."
allow_globs:
  - "approvals/**"
deny_globs: []
expected_deliverable: "A verdict file at approvals/<date>-<gate>*.md."
```

### researcher

```agent-role
name: researcher
purpose: "Researches mean reversion strategies, data sources, and statistical methods. Writes analysis docs and notebooks."
allow_globs:
  - "research/**"
  - "notebooks/**"
  - "docs/**"
deny_globs: []
expected_deliverable: "Research notes, strategy analysis, statistical findings."
```

### builder

```agent-role
name: builder
purpose: "Implements strategy code, backtesting engine, data pipelines, and tests."
allow_globs:
  - "src/**"
  - "tests/**"
  - "scripts/**"
  - "DEBUG_LOG.md"
deny_globs: []
expected_deliverable: "Working Python modules with passing tests."
```

### reviewer

```agent-role
name: reviewer
purpose: "Reviews code changes for correctness, style, and adherence to project conventions."
allow_globs:
  - "reviews/**"
deny_globs:
  - "src/**"
  - "tests/**"
expected_deliverable: "Review reports with findings and recommendations."
```

### harness-auditor

```agent-role
name: harness-auditor
purpose: "Independently audits harness/governance integrity and adversarially reviews changes to the harness, hooks, gate config, and governance. Oversees that the orchestrator's own moves stay within the harness — the watcher that watches the rule-writer."
allow_globs:
  - "audits/**"
deny_globs:
  - "src/**"
  - "tests/**"
expected_deliverable: "Audit reports + verdicts at audits/<date>-<topic>.md."
```

The harness-auditor inherits the common deny-list (governance/**, harness/**,
.claude/**, .harness/**, …), so it can **read** the harness and hooks but never
**write** them: it audits and recommends; the orchestrator (or a builder)
implements any fix it surfaces. Its only write-scope is `audits/**`.
