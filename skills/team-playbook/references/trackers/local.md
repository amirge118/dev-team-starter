# Tracker adapter: local (no external tool)

The default. Every work item is a section in `docs/BACKLOG.md` in the repo, so the plan works offline and the history is in git.

## Format
```markdown
# Backlog

## Sprint 1 — <goal> (active)

### T-12 · Add time-slot picker
- type: story | task | bug | epic
- status: todo | in-progress | in-review | done | blocked
- owner: agent-frontend
- area: frontend
- priority: P0 | P1 | P2
- points: 3
- parent: T-3
- blocks: T-14
- links: PR https://..., design https://...
- goal: ...
- acceptance:
  - [ ] Given ... When ... Then ...
- failure case: ...
- out of scope: ...
- verify by: ...
- log:
  - 2026-12-08 agent-frontend: started, branch feat/T-12-time-slot-picker

## Later
### T-30 · ...
```

## Rules
- `goal` to `verify by` are the work item card from `references/planning.md`.
- Keys are `T-<n>`. Take the next number after the highest key in the file. Never reuse a key.
- Only the team-lead creates sprint headings, moves items between sprints and marks `done`.
- Agents change only their own items: status, links and a dated line in `log`.
- Blocked: `status: blocked` plus a log line naming the blocker and the owner.
- Releases: a `## Release vX.Y.Z` heading listing the shipped keys.
- Commit backlog changes together with the work they describe. If the change is planning only, commit it as `docs(backlog): ...`.

## Status flow
`todo → in-progress → in-review → done`, with `blocked` possible at any step.
