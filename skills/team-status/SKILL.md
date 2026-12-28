---
name: team-status
description: "Use when the user asks for the progress of a project the AI dev team is building — e.g. \"what's the status\", \"where are we\", \"progress report\", \"sprint report\", \"what was done this week\", \"/team-status\", or in Hebrew \"מה הסטטוס\", \"איפה אנחנו עומדים\", \"דוח התקדמות\". Produces a short read-only report from the configured tracker (or docs/BACKLOG.md), GitHub PRs/CI and the hosting deployments."
metadata:
  version: "1.0.0"
---

# Team status report

A concise, read-only progress report from live data, in `language.user`. Change nothing.

1. **Project.** Read `.claude/dev-team.json` and `docs/STATUS.md`. No config → say the project isn't set up and suggest `project-setup` / `project-adopt`; stop.
2. **Tracker** (per `team-playbook` `references/trackers/<tracker.type>.md`): items in the active sprint by status (todo / in progress / in review / done / blocked), points done vs total, blocked items with their blocker, open bugs by priority. For a period question ("this week"), list items changed in that period.
   - `local`: parse `docs/BACKLOG.md`; use `git log --since` on it for period questions.
3. **GitHub:** `gh pr list --state open` with check status; last CI run on `branches.integration` (`gh run list -b <branch> -L 1`). If `gh` is unavailable, say so and skip.
4. **Deployments** (only integrations that are enabled): latest staging and production deployment state and URLs.
5. **Right now:** run the live command from the session-start message (`tools/insights/live.py --project <path>`): open approval prompts, running and quiet agents, last handoffs.
6. **Report:**
   - One status line (green / yellow / red) + sprint goal and percent complete.
   - Waiting for the user, first, with the minutes: open prompts and gates. Then quiet agents, which may be stuck.
   - Done · in progress · in review · blocked — with issue keys (links where the tracker has URLs).
   - Open bugs, risks, decisions waiting for the user (from `docs/STATUS.md`).
   - Links: board or backlog file, staging, production.
   - Name any source you could not read rather than guessing its numbers.

Keep it under ~20 lines. For trends (rising cost, slow approvals, items that keep failing review) point to `team-health`.
