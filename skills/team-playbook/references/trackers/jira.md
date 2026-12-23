# Tracker adapter: Jira (Atlassian connector)

Needs the `Atlassian` MCP server (`templates/project/mcp/atlassian.json`) and these config fields: `tracker.site`, `tracker.cloud_id`, `tracker.project_key`, `tracker.board_id`. Never hard-code them anywhere else. Always pass `cloudId` from the config as a top-level argument.

## Project
- One Jira **Scrum** project per software project. The connector cannot create projects, so the user creates one (or names an existing one) and `project-setup` records its key.
- `project-setup` resolves `cloud_id` with `getAccessibleAtlassianResources` and `board_id` with `listJiraBoards`.

## Tools
Tool names can differ between connector versions. If a call fails, inspect the connector's tool list or `discover` instead of guessing.
- Primary: `createJiraIssue`, `editJiraIssue`, `getJiraIssue`, `searchJiraIssuesUsingJql`, `transitionJiraIssue`, `addOrEditJiraIssueComment`.
- Read (through `executeRead`): `listJiraProjects`, `listJiraProjectIssueTypesMetadata`, `listJiraBoards`, `listJiraBoardSprints`, `getJiraBoardSprintData`, `listJiraIssueTransitions`, `listJiraStatuses`, `getJiraProjectVersions`.
- Write (through `executeWrite`): `createJiraIssueLink` (Blocks / Relates), `createJiraIssueRemoteIssueLink` (PR, design, preview and docs URLs).
- Team-lead only (through `executeDestructive`): `manageJiraSprint` (create / addIssues / start / close) and `manageJiraProjectVersion` (create / release).

## Mapping
| Concept | Jira |
|---|---|
| Milestone | Sprint with a goal; a release is a Fix Version `vX.Y.Z` |
| Feature area | Epic |
| User story | Story under its Epic, with acceptance criteria as a checklist |
| Technical work | Task, or a Subtask under a Story |
| Defect | Bug, linked `Relates` to its story |
| Design work | Task with the `area-design` label and a design link |

## Fields
- Summary: English and imperative. Description: English, with the work item card from `references/planning.md` (acceptance as a checklist) and doc links.
- Labels: the owner (`agent-pm`, `agent-architect`, `agent-designer`, `agent-frontend`, `agent-backend`, `agent-qa`, `agent-security`, `agent-devops`) plus an `area-*` label.
- Priority: Highest (P0 blocker) / High (P0) / Medium (P1) / Low (P2). Story points: 1, 2, 3, 5 or 8; split anything larger.
- Agents act under the user's account, so the `agent-*` label shows ownership, not the Assignee.

## Status flow
`To Do → In Progress → In Review → Done`. Transition by name after reading `listJiraIssueTransitions`. If the board has no "In Review" column, ask the user once to add it; until then keep the issue In Progress with the comment "In review: <PR link>".

| Event | Who | Action |
|---|---|---|
| Starts work | dev / designer / devops | → In Progress + comment with the branch |
| Opens a PR / finishes a design | same | → In Review + web link + summary comment |
| Requests changes | QA / security | → In Progress + comment with the findings |
| PR merged | team-lead | → Done + comment with the merge commit and preview URL |
| Bug found | QA | create a Bug in the active sprint, `Relates` to the story |
| Blocked | anyone | add the `blocked` label + comment naming the blocker and the owner |

## GitHub ↔ Jira
The issue key goes in the branch name, the commits and the PR title. Recommend the free **GitHub for Jira** app so PRs and deployments show up on each issue.
