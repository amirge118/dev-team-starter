# Tracker adapter: Linear

Needs the `Linear` MCP server (`templates/project/mcp/linear.json`) and `tracker.team` (the team key, e.g. `ENG`) in the config. Inspect the connector's tool schemas before the first call. Typical tools are list/get/create/update for issues, comments, projects and cycles. Do not assume names.

## Mapping
| Concept | Linear |
|---|---|
| Milestone / sprint | Cycle; a release is a Project milestone or a label `release:vX.Y.Z` |
| Feature area | Project (or a parent issue) |
| User story / task | Issue with labels `type:story` / `type:task`; sub-issues for breakdowns |
| Defect | Issue with label `type:bug`, related to the story |
| Design work | Issue with label `area:design` and a design link attachment |

## Fields
- Title: English and imperative. Description: the work item card from `references/planning.md`, with acceptance as a checklist.
- Labels: the owner `agent:<role>` and `area:<area>`. Priority: Urgent (P0 blocker) / High (P0) / Medium (P1) / Low (P2). Estimate: 1, 2, 3, 5 or 8.
- Dependencies: the "blocks" relation.

## Status flow
`Todo → In Progress → In Review → Done`. Workflow state names are per team, so read the team's states once at setup and record any renamed ones in `docs/STATUS.md`. Events and who acts on them are the same as in the Jira adapter's table. The issue identifier (`ENG-12`) is the `<KEY>` in branches, commits and PR titles.
