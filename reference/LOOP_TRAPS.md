# Loop Traps and Design Boundaries

A living catalog of known patterns that cause agents to loop
unproductively. Consult this when you detect you're stuck. Each
entry names the symptoms, explains why it happens, and gives the
correct exit.

Add new entries as you discover new traps during the project.

---

## agent-trap: stop-hook-lint-cycle

**Symptoms:** Agent tries to stop, Stop hook blocks with "ruff
reports issues", agent fixes one lint error, introduces another,
tries to stop again, blocked again. Repeats 3+ times.

**Root cause:** The fix for one ruff violation introduces a new one
(e.g., removing an unused import causes a missing-import error
downstream).

**Correct exit:** Run `make check-fast` manually, read ALL errors
at once, fix them in a single batch, THEN try to stop. Do not
fix-one-and-stop in a loop.

---

## agent-trap: mypy-strict-stub-gap

**Symptoms:** mypy `--strict` reports missing stubs or `Any` type
errors on a third-party library. Agent adds `# type: ignore`,
which triggers the suppression-grep anti-pattern, so it removes it,
then mypy fails again.

**Root cause:** Third-party library has incomplete type stubs.
Agent is caught between "mypy demands stubs" and "suppressions
need justification."

**Correct exit:** Add `# type: ignore[<code>]` with inline comment,
AND write justification in DEBUG_LOG.md. Both steps together break
the loop. For pervasive use, add `[[tool.mypy.overrides]]` in
pyproject.toml and document in DEBUG_LOG.md.

---

## agent-trap: iteration-ceiling-same-error

**Symptoms:** Agent has hit the same error 3+ iterations. Each
"fix" doesn't change the error or introduces a sibling.

**Root cause:** Agent doesn't understand the constraint well enough.
Retrying variations won't converge.

**Correct exit:** After 3 iterations on the same error, halt. Write
DEBUG_LOG.md summary. Surface to orchestrator with the specific
error and approaches attempted.

---

## by-design: credentials-file-access

**Symptoms:** Hook denies reading `.env` or `.secrets/`. Agent
keeps trying alternative paths.

**Root cause:** The secrets-deny hook blocks ALL credential file
access. This is intentional.

**Correct exit:** Stop trying. Credentials are available via
`os.environ`. The user sourced `.env` before launching Claude.
Never attempt to read, write, copy, or cat credential files.

---

## by-design: protected-directory-modification

**Symptoms:** Hook denies reads/writes to `.devcontainer/`. Agent
wants to change its contents.

**Root cause:** The user manages `.devcontainer/` outside Claude.
The hook enforces this structurally.

**Correct exit:** Stop trying. If a change is needed, tell the
user what change is needed and why. Do not attempt it yourself.

---

## by-design: gate-weakening

**Symptoms:** Agent modifies pyproject.toml, Makefile, or config
to relax lint/type/test rules.

**Root cause:** The gate config is set by the user/orchestrator.

**Correct exit:** Fix the code to satisfy existing rules. If the
rule is genuinely wrong, halt and propose a change to the
orchestrator with rationale. Never silently weaken the gate.

---

## self-inflicted: fix-introduces-new-violation

**Symptoms:** Fixes error A, introduces B. Fixes B, reintroduces A.
Cycle length 2-4 iterations.

**Root cause:** Local fixes without understanding the dependency
between violations.

**Correct exit:** Stop after detecting the cycle. Read the FULL
error list from `make check`. Understand ALL violations before
changing anything. Write a single fix addressing all of them.

---

## self-inflicted: test-chasing

**Symptoms:** Changes production code to pass test X, breaks test Y.
Changes code to pass Y, breaks X. Code oscillates.

**Root cause:** Tests assert conflicting behavior, OR the production
code needs a design change, not a local patch.

**Correct exit:** Stop changing production code. Read ALL failing
tests. If tests contradict, escalate (deciding which is wrong is
the orchestrator's call). If they agree, the code needs a design
change.

---

## agent-trap: hook-protocol-mismatch

**Symptoms:** A hook blocks an action but the reason references a
pattern the agent doesn't think it triggered.

**Root cause:** Hooks use surface-level pattern matching (shlex,
substring scan). They can false-positive on commands where a denied
path appears as a non-path argument.

**Correct exit:** Rewrite the command to avoid the triggering
substring. If impossible without changing semantics, escalate.
