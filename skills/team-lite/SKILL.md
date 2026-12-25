---
name: team-lite
description: "Lite mode of the AI dev team for small, contained changes — a bug fix, a copy or style tweak, a small refactor, a dependency bump, a missing test — e.g. \"quick fix\", \"small change\", \"fix this bug\", \"/team-lite\", or in Hebrew \"תיקון קטן\", \"באג קטן\", \"שינוי קטן\". Runs one developer agent, QA (and the security reviewer when needed) and a merge, with no PRD, architecture, design stage or sprint planning. Escalates to team-lead when the change turns out to be bigger."
metadata:
  version: "1.0.0"
---

# Team Lite

The lead's fast path: the same quality bar, a fraction of the ceremony. Load `team-playbook` and read `.claude/dev-team.json` first. No config → route to `project-setup` / `project-adopt`, like the full flow.

## Fits lite only if all are true
- One area (frontend **or** backend **or** devops), expected diff under ~200 changed lines.
- No new user-facing feature, no new screen, no design decision.
- No schema migration, no change to authentication or access rules, no new dependency (a version bump of an existing one is fine), no production infrastructure change.
- Acceptance is obvious from the request (or one clarifying question settles it).

If any is false — or becomes false while working — stop, tell the user in one line why, and switch to `team-lead`. Anything that would need a gate other than release is not lite.

## Flow
1. **Track.** Create one item per the tracker adapter (type bug or task, owner label, and the work item card from `team-playbook` `references/planning.md`, one line per field). With the `local` tracker, append it to `docs/BACKLOG.md` under the active sprint or a `## Lite` heading.
2. **Do.** Delegate to the one matching agent (frontend-developer, backend-developer or devops-engineer) with a short brief: issue key, the change, the work item card, "regression test first when it is a bug", get the branch ready for review (`references/git-workflow.md`), open a PR, finish with the handoff block.
3. **Review.** qa-engineer on the PR. Add security-reviewer only if the diff touches a trigger in the team-lead's security routing list (`modules.security_review`), and name that trigger in the Agent call. Most lite changes have none. It is read-only, so launch it directly without asking.
4. **Merge.** When CI is green and reviews pass, squash-merge into `branches.integration` and close the item — asking the user first unless `approvals.lead_merges_to_integration` is true. If agents may not push, ask the user before pushing the branch and opening the PR. If `branches.integration` equals `branches.production`, ask the user before merging — that merge is a production release.
5. **Report.** Two or three lines to the user in `language.user`: what changed, PR link, checks run. Append a one-line entry to the handoff log in `docs/STATUS.md` if it exists.

Never skip: the tracker item, the PR, QA review, green CI. Lite removes planning, not verification.

When the repository can't run this flow (no remote, no integration branch, no CI or checks), say what is missing and offer `project-setup` to fix it first. Don't suggest skipping the PR, QA or CI: that is the user's decision to raise, not yours to recommend.

When the work fails, follow the team-lead's section 3, step 3 (same agent, then one run on `opus`, then the user). The team-lead's "Lead economy" rules apply here too: delegate the change instead of making it in the main session, batch checks into few commands, and keep their output small.
