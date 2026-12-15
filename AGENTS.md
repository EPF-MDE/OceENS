# AGENTS.md - Operational Manual for OceENS

This document serves as the authoritative guide for any agent (human or AI) working within the `OceENS` repository. It defines the standards, workflows, and recovery protocols required to maintain codebase health and prevent session degradation.

## 1. Core Principles
*   **Verification over Assumption**: Never assume a change works; prove it with `pytest` or command-line evidence.
*   **Traceability**: Every significant architectural decision must be documented in `docs/adr/` or `GLOSSARY.md`.
*   **Modular Integrity**: Business logic belongs in its domain's package (`src/oceens/surveys/`, `src/oceens/accounts/`...), which knows nothing of HTTP (`docs/adr/0004-business-packages-know-nothing-of-http.md`); routing logic belongs in `src/oceens/routers/`.

## 2. The Golden Rules of OceENS Development
1.  **Tests are Mandatory**: No feature is "Done" until a corresponding test exists and passes in `tests/`.
2.  **Linting is Non-Negotiable**: All code must pass `ruff` checks before being considered for commit.
3.  **No Comments in Python**: `uv run python scripts/check_comments.py` must pass. Decisions go into `docs/adr/`, terms into `GLOSSARY.md`.
4.  **Doc-Sync**: If you change `pyproject.toml` (then `uv lock`), `.env`, or a function signature, update the documentation immediately.

## 3. Workflow: The Main Flow (Idea $\to$ Ship)
1.  **Exploration/Grilling**: Use `/grill-with-docs` to refine requirements and build a shared vocabulary in `GLOSSARY.md`.
2.  **Specification**: For multi-session tasks, use `/to-spec` and `/to-tickets` to create an actionable task graph.
3.  **Implementation**: Drive development using `/tdd` (Test-Driven Development). Write the test, watch it fail, then write the code.
4.  **Verification**: Run `pytest` and `ruff`.
5.  **Review/PR**: Use `/code-review` for standard compliance and `/pr` to shape the Pull Request body.

## 4. Session Hygiene & Handover Protocol
To prevent "Context Drift" (where the agent loses track of the original goal), follow this checklist at every phase boundary:

### End-of-Session Checklist
- [ ] **Verify**: All new tests pass? (`pytest`)
- [ ] **Lint**: Code is formatted and linted? (`ruff`)
- [ ] **Sync**: `GLOSSARY.md` or `docs/adr/` updated with new terms/decisions?
- [ ] **Summarize**: Create a brief summary of progress and "Next Steps" for the next session.
- [ ] **Handoff**: Use `/handoff` if moving to a new directory or subagent.

## 5. Error Recovery (The Rescue Plan)
If a session begins to go "sour" (e.g., increasing errors, hallucinated imports, or broken dependencies):
1.  **Stop**: Cease all feature development immediately.
2.  **Audit**: Run `ruff check .` and `pytest`. Identify the specific point of failure.
3.  **Revert/Fix**: Use `git checkout` to revert breaking changes or fix the identified bug.
4.  **Stabilize**: Perform a `/stabilize` routine: re-list the directory structure and verify the environment.

## 6. Developer Tools & Verification
*   **Testing**: `pytest` (located in `tests/`)
*   **Linting/Formatting**: `ruff`
*   **Environment Management**: `uv sync` (creates `.venv`)
*   **Launch Command**: `uv run oceens` (`./launch.sh` on the server)

## 7. Package Boundaries
Machine-checked, so read `src/oceens/README.md` before adding a package or importing across one. The two commands: `uv run tach check` and `uv run python scripts/check_cycles.py`.

## 8. Agent Skills

### Issue Tracker
Issues live in GitHub Issues on `EPF-MDE/OceENS` (always pass `-R EPF-MDE/OceENS` to `gh`). See `docs/agents/issue-tracker.md`.

### Triage Labels
Default vocabulary: `needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`. See `docs/agents/triage-labels.md`.

### Domain Docs
Single-context: `GLOSSARY.md` + `docs/adr/` at the repo root. See `docs/agents/domain.md`.
