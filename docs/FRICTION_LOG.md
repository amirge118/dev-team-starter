# Friction log: what bothers the user about the team

Cross-project roll-up of what the user finds frustrating in how the team works. Each project records rows in its own `docs/FRICTION.md` (the team-lead adds them when the user raises something); at each checkpoint, collect the new rows here, group them by area, and turn repeated ones into changes in `docs/IMPROVEMENT_PLAN.md`.

Collect: `for p in ~/Dev/Her ~/Dev/gerson ~/Dev/ragy ~/Dev/CursorP/agentsForStocks; do [ -f "$p/docs/FRICTION.md" ] && { echo "== $p"; grep '| open' "$p/docs/FRICTION.md"; }; done`

| Date | Project | Area | What bothered the user | Example | Change | Status |
|---|---|---|---|---|---|---|
| 2026-12-10 | all | planning | Plan stages are unclear from one to the next; milestones are wide layer buckets instead of something that stands and is then widened | gerson sprints "Foundations: green gates, CI and the confirmed security holes" (9 mixed items); Her backlog sections 0/0b/0c/1–4 | P10 | applied 2026-12-10, plugin 1.4.0 |
| 2026-12-10 | all | summaries | Summaries at each stage are not structured enough; it is hard to see what was done and what comes next | gate and sprint summaries had no fixed format | P11 | applied 2026-12-10, plugin 1.4.0 |
| 2026-12-10 | jobOps | approvals | Constant production-approval prompts for simple checks | 178 production prompts in recorded sessions: collector `status`, `launchctl list`, `sqlite3` reads | jobOps patterns narrowed (status, list/print, `sqlite3 -readonly` free): replay 178 → 104, 0 new; `jobs:list-groups` freed by the user's decision (36 more); a LESSONS rule for `-readonly` (about 41 more), branch `docs/lesson-sqlite-readonly` | applied 2026-12-10 |
| 2026-12-10 | all | cost | Unclear how the Sonnet vs Opus agent cost is measured and whether Opus would need fewer calls | the estimate assumed the same tokens per run | E1 | open: needs a same-task comparison |
