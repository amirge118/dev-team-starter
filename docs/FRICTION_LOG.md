# Friction log: what bothers the user about the team

Cross-project roll-up of what the user finds frustrating in how the team works. Each project records rows in its own `docs/FRICTION.md` (the team-lead adds them when the user raises something); at each checkpoint, collect the new rows here, group them by area, and turn repeated ones into changes in `docs/IMPROVEMENT_PLAN.md`.

Collect the open friction rows and the `[team]` lessons from every project that has a team config:

```bash
find ~/Dev -maxdepth 5 -path '*/.claude/dev-team.json' -not -path '*/node_modules/*' -not -path '*/worktrees/*' | while read -r c; do
  p="${c%/.claude/dev-team.json}"; echo "== $p"
  if [ -f "$p/docs/FRICTION.md" ]; then grep '| open' "$p/docs/FRICTION.md"; else echo "no docs/FRICTION.md"; fi
  grep -s '\[team\]' "$p/docs/LESSONS.md"
done
```

| Date | Project | Area | What bothered the user | Example | Change | Status |
|---|---|---|---|---|---|---|
| 2026-12-10 | all | planning | Plan stages are unclear from one to the next; milestones are wide layer buckets instead of something that stands and is then widened | gerson sprints "Foundations: green gates, CI and the confirmed security holes" (9 mixed items); Her backlog sections 0/0b/0c/1–4 | P10 | applied 2026-12-10, plugin 1.4.0 |
| 2026-12-10 | all | summaries | Summaries at each stage are not structured enough; it is hard to see what was done and what comes next | gate and sprint summaries had no fixed format | P11 | applied 2026-12-10, plugin 1.4.0 |
| 2026-12-10 | jobOps | approvals | Constant production-approval prompts for simple checks | 178 production prompts in recorded sessions: collector `status`, `launchctl list`, `sqlite3` reads | jobOps patterns narrowed (status, list/print, `sqlite3 -readonly` free): replay 178 → 104, 0 new; `jobs:list-groups` freed by the user's decision (36 more); a LESSONS rule for `-readonly` (about 41 more), branch `docs/lesson-sqlite-readonly` | applied 2026-12-10 |
| 2026-12-10 | all | cost | Unclear how the Sonnet vs Opus agent cost is measured and whether Opus would need fewer calls | the estimate assumed the same tokens per run | E1 | open: needs a same-task comparison |

## Lessons moved into the plugin

Lessons that more than one project recorded, or that would apply in any project. This repository is public, so write the rule, not the project's details.

| Date | Lesson | Seen in | Change |
|---|---|---|---|
| 2026-12-22 | A read-only agent switched the branch of the main checkout while reading a PR | 2 projects | Playbook section 4: read other branches with `git show` or `git diff`. A project whose services run from the main checkout can also set `guard.protect_main_checkout` |
| 2026-12-22 | Two lead sessions merged or released in the same repository at the same time | 2 projects | team-lead: look for another lead session in the state check that opens a round |
| 2026-12-22 | GitHub answered "Repository not found" because another `gh` account was active | 2 projects | `references/git-workflow.md`, section "Repository not found" |
| 2026-12-22 | A pushed PR that conflicts can't be rebased, because force push is forbidden | 1 project | `references/git-workflow.md`, section "Ready for review": merge the integration branch instead |
