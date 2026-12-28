# `docs/STATUS.md` format

The team's shared memory, kept by the team-lead: stage, gates, decisions, open questions and risks. Task progress lives in the tracker, and agents' full reports in the handoff store (playbook section 3b). Write the prose in `language.docs`; keep the headings below so tools can find sections.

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
<!-- the team-lead, one line per round, newest first: date, what merged, the next step -->
```

## Stage summary (team-lead to the user)

Sent at every gate, at sprint end, when a milestone closes and when a round ends. It is a message to the user in `language.user`, also posted on the epic. Keep the section order so the user always knows where to look. Lead with the outcome and stay under about 25 lines. Each section takes 1–3 lines; leave none out (write "none" instead).

```markdown
## <Stage or milestone>: <outcome in one line>

**Where we are:** stage <n> of the flow (<name>) · milestone <Mx> (<kind>) · <done>/<total> items.
**What stands now:** what works for the user, and how to see it (link, preview URL, command).
**What was done:** up to 5 items with links (PRs, docs, design).
**Decisions and assumptions:** what was decided, and which assumptions you should confirm.
**Not in yet, on purpose:** what is missing, and the milestone it lands in.
**What's next:** the next stage or milestone, what it adds to what stands, and why it comes now.
**What I need from you:** an approval or answer, or "nothing, continuing".
```

When `language.user` is a right-to-left language (Hebrew, Arabic), start every heading, line, list item and table cell with a word in that language, and keep code, file names and identifiers mid-line.
