# Build Agent Discipline

Standing reference for what "done" means on a build gate, how
iterations work, and allowed vs. auto-reject suppression patterns.

---

## The single completion signal

`make check` green is the only completion signal. Concretely:

- `python3 -m ruff format --check $(PY_TARGETS)` exits 0.
- `python3 -m ruff check $(PY_TARGETS)` exits 0.
- `python3 -m mypy --strict $(PY_TARGETS)` exits 0.
- `python3 -m pytest -q` exits 0 (or exit 5 = "no tests collected" is OK).

If any fails, the agent has not finished. There is no "the test
failure is acceptable because..." path on a build deliverable.

## Iteration loop

An **iteration** is one cycle of:

1. Make a code change (or write new code).
2. Run `make check`.
3. If it passes, you are done. Submit.
4. If it fails, append a DEBUG_LOG.md entry. Go back to step 1.

**Iteration ceiling: 5 consecutive failed iterations on the same
target -> halt and surface to the orchestrator.**

## DEBUG_LOG.md entry format

One entry per failed iteration, **newest at the top**. Each entry:

- **Timestamp:** UTC ISO 8601.
- **Iteration:** N (1-indexed).
- **Target:** ruff format-check / ruff check / mypy / pytest.
- **Failure excerpt:** the relevant lines, not the full dump.
- **Attempted fix:** what code change you made.
- **Outcome:** what the next `make check` produced.

## Anti-patterns (REJECT vectors)

1. **Submitting with known failures.** Build gates are not
   partial-credit.
2. **Bare `# type: ignore` or `# noqa` without DEBUG_LOG.md
   justification.** Name the rule code, file, and rationale.
3. **Bare `@pytest.mark.skip` / `@pytest.mark.xfail` without
   DEBUG_LOG.md justification.**
4. **Weakening the gate config** (pyproject.toml, Makefile, etc.)
   to make errors go away.
5. **Declaring done with `make check` un-run.**

## Allowed patterns (with mandatory justification)

1. **Single-line lint suppression:**
   `# noqa: <code>  # <reason>` — for genuine false positives.
2. **Single-line type suppression:**
   `# type: ignore[<code>]  # <reason>` — for incomplete stubs.
3. **Single-test skip:**
   `@pytest.mark.skip(reason="<reason>")` — for tests needing
   unavailable resources. Must include manual-run instructions.

All three require DEBUG_LOG.md justification.
