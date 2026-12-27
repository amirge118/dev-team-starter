---
name: team-health
description: "Use every few days, or when the user asks whether the AI dev team is stuck, slow or getting more expensive — e.g. \"team health\", \"what is blocking the team\", \"why is it slow\", \"agent costs went up\", \"which approvals can I drop\", \"/team-health\", or in Hebrew \"בריאות הצוות\", \"איפה אני נתקע\", \"למה זה איטי\", \"עלויות הסוכנים\", \"אילו אישורים אפשר להוריד\". Measures approval waits, items that keep failing review or never merge, and rises in agent cost and time across all team projects, then proposes one to three fixes. For the progress of one project use team-status."
metadata:
  version: "1.1.0"
---

# Team health check

Measure, explain, propose. Everything here is read-only until the user picks a change. Answer in `language.user` of the current project's `.claude/dev-team.json`, or in the user's language when there is none.

1. **Measure.** Run both from the plugin's root (two folders above this file):
   `python3 -I tools/insights/health.py --github` (the last 4 days against the 14 before; `--days N` for another period; read-only) and `python3 -I tools/insights/live.py` (what is open right now).
   When the report says GitHub could not be read for a project that has a GitHub remote, run it again with `GH_TOKEN=$(gh auth token --user <repository owner>)` in front, if `gh auth status` lists that account. Otherwise name the project as not measured.
2. **Explain the findings.** For each `high` and `medium` finding, look for its cause before you report it, with one or two targeted reads:
   - Approval waits: which kind of prompt, in which project, asked by which agent (`events.jsonl` of `tools/insights/insights.py`, or the live log).
   - Items rejected repeatedly: the stored reports (`live.py --project <path> --item <KEY>`). Name what the reviewers rejected each time.
   - A rise in cost or time: compare the item sizes. Harder items are a reason, not a problem; say which one it is, or that you can't tell.
   - A repeated cause of rejection: read two or three of the stored reports with that cause and propose one change to the brief, the build loop or a shared check.
   - Items merged without an approving review: read the item's last review before you call it a gap. A review outside the team or an unusual verdict line also lands here.
   - CI that never started: name the reason from `gh run view <run-id>`. Only the user can fix billing (`../team-playbook/references/git-workflow.md`, "CI that did not start").
   - Items without a merge: check the tracker first. Work that was merged under another name or dropped on purpose isn't stuck.
3. **Report**, at most 25 lines:
   - Waiting for the user right now, with the minutes.
   - Up to three problems: the number, the cause, the proposed fix.
   - What improved since the last check: the previous folder in `~/.dev-team-insights/health/` holds its `numbers.json`.
   - Approvals the data allows to open, each with its count and what could go wrong (`../team-playbook/references/trust.md`).
   - What the numbers can't show: waits are an upper bound until the live log has data, and a small count proves little.
4. **Ask which fixes to apply.** An approval setting changes only after the user's explicit yes for that project. Record what was chosen in the project's `docs/FRICTION.md`, so that the next check can tell whether it helped.
