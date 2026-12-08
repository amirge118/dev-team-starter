# `docs/STATUS.md` format

The team's shared memory. Every agent appends a handoff block; the team-lead keeps the header current. Task progress itself lives in the tracker. Write the prose in `language.docs`; keep the headings below so tools can find sections.

```markdown
# Project status: <project.name>

| Field | Value |
|-------|-------|
| Current stage | 4 - Development (Sprint 1, Milestone M1) |
| Mode | full |
| Tracker | <type> · <project key / team / repo> · <board URL or docs/BACKLOG.md> |
| Repo | <URL> |
| Design | <Figma URL or docs/DESIGN.md> |
| Staging | <URL> |
| Production | <URL or "not released"> |

## Gates
- [ ] Gate 0 — adoption (config, toolchain, baseline, reviews, backlog; existing projects only)
- [ ] Gate 1 — plan (PRD + architecture + backlog)
- [ ] Gate 2 — design
- [ ] Gate 3 — production release

## User decisions
- YYYY-MM-DD: ...

## Open questions
- ... (addressed to: <role>)

## Risks
| Risk | Impact | Owner | Mitigation |
|------|--------|-------|------------|

## Baseline (<YYYY-MM-DD>)
<!-- project-adopt, and again after a toolchain change. One row per commands.* slot. -->
| Command | Result | Notes |
|---|---|---|
| `commands.test` — `<command>` | pass / fail / not-run | first failing line, or why not run |

## Handoff log
<!-- newest first -->
```

## Handoff block (every agent appends this)

```markdown
### <YYYY-MM-DD HH:MM> · <agent-name> · <stage>
**Summary:** 3–10 lines.
**Tracker:** <KEY-12> → In Review (plus issues created/updated)
**Deliverables:** files / PRs / design links / deployments.
**Checks run:** command → pass/fail (paste the failing line, not the whole log). Name any check that could not run, including tools listed in `docs/TOOLING.md` that are not installed.
**Counts:** derived from your own findings table (e.g. 1 high, 4 medium), never estimated.
**Decisions:** ... (ADR-xxxx if relevant)
**Assumptions:** ...
**Blockers / questions:** ... (addressed to whom)
**Next:** <agent-name> — <what>
```
