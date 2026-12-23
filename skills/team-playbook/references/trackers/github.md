# Tracker adapter: GitHub Issues

Uses the `gh` CLI, or the GitHub MCP server when `integrations.github_mcp.enabled` is true. Needs `tracker.repo` (`owner/name`) in the config.

## Mapping
| Concept | GitHub |
|---|---|
| Milestone / sprint | Milestone with a due date and a goal in its description |
| Feature area | Issue with label `type:epic`, plus a task list of its children |
| User story / task / bug | Issue with label `type:story` / `type:task` / `type:bug` |
| Ownership | Label `agent:<role>` (agents run under the user's account) |
| Area | Label `area:<area>` |
| Priority | Labels `P0` / `P1` / `P2` |
| Dependencies | The line `Blocked by #<n>` in the body; GitHub sub-issues where available |
| Board | Optional GitHub Project; status comes from labels when there is no Project |

## Commands
- Body: the work item card from `references/planning.md`, with the acceptance checks as a task list.
- Create: `gh issue create -R <repo> --title "..." --body-file body.md --label type:story,agent:pm,area:frontend --milestone "Sprint 1"`
- Update status: `gh issue edit <n> -R <repo> --add-label status:in-review --remove-label status:in-progress`
- Comment: `gh issue comment <n> -R <repo> --body "..."`
- Close when merged: put `Closes #<n>` in the PR body so the merge closes the issue.
- List: `gh issue list -R <repo> --milestone "Sprint 1" --json number,title,labels,state`

## Organizing the work
- One milestone per sprint (`Sprint 1 — <goal>`, with a due date), plus one per release (`v0.1.0`).
- One GitHub Project (board) per repository, with a `Status` field (`Todo`, `In Progress`, `In Review`, `Done`, `Blocked`) and a `Priority` field. The labels stay the source of truth; the board is the view. Creating the Project is a remote write: ask the user first.
- Epics are `type:epic` issues with a task list of their children, so progress shows on the epic.

## Draft mode (no repo yet, or remote writes not approved)
Write the items in `docs/BACKLOG.md` using the local adapter's format, with draft keys `T-<n>` and an extra `labels:` line listing the GitHub labels. When the repo exists and the user approves, file each draft with `gh issue create`, record `T-<n> → #<m>` in the item's `log:`, and from then on use `GH-<m>`.

## Status flow
Labels `status:todo → status:in-progress → status:in-review`, then closed = done. `status:blocked` plus a comment naming the blocker. Run `project-setup` once to create the labels. The key in branches and PR titles is `GH-<n>`.
