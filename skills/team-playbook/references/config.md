# Project config: `.claude/dev-team.json`

One file per project, created by `project-setup` or `project-adopt` from the plugin's `templates/project/dev-team.json`. It is the only place project-specific facts live. Keep secrets out of it; it is committed to the repo.

| Field | Values | Read by |
|---|---|---|
| `schema_version` | `2` (v1 configs still work; `project-setup` sync migrates them) | hooks, setup |
| `project.name`, `project.summary` | free text | everyone |
| `language.user` | language code, e.g. `en`, `he` | team-lead and every handoff to the user |
| `language.docs` | language code | everyone writing `docs/*.md` |
| `mode.default` | `full` or `lite` | team-lead (which flow to suggest for ambiguous requests) |
| `stack.pack` | `generic` or `nextjs-supabase` (add your own under `references/stacks/`) | architect, devs, QA, devops |
| `stack.layers` | list of layer names, e.g. `["shell", "python", "docker"]`; see `references/layers/README.md`. A layer without a file there is allowed and researched per `toolchain.md` | architect, devs, QA, security, devops, hooks (drift) |
| `stack.package_manager` | e.g. `pnpm`, `npm`, `uv`, `poetry`, `go` | devs, devops |
| `commands.*` | exact shell commands; empty = not available. Slots: `install`, `lint`, `typecheck`, `test`, `e2e`, `build`, `security_scan`, `release`, `release_verify`. `release` is the one command that ships to production (it may ask for approval once); `release_verify` only reads the running system and prints a pass/fail table, so it asks for nothing. Empty for projects with no release. Several tools in one slot are chained with `&&`. Chosen per `toolchain.md` | devs, QA, security, devops, lite flow |
| `branches.integration` | branch PRs merge into (staging) | everyone, hooks |
| `branches.production` | branch that deploys to production; may equal `integration` for projects without a release branch | devops, hooks |
| `environments` | list of `{ "name", "kind", "production", "access_patterns", "notes" }`. `kind`: `local`, `vm`, `container`, `cloud`, `hosting` or `database`. `production`: `true` for anything real users or real data depend on. `access_patterns`: regexes for commands that reach that environment (e.g. `\\blimactl\\s+shell\\s+agent-lab\\b`, `\\bssh\\s+prod-host\\b`); the guard asks before any match on a production environment. Empty list = only branches describe deployment | devops, QA, architect, hooks |
| `tracker.type` | `local`, `jira`, `linear`, `github` | everyone |
| `tracker.site` / `cloud_id` / `project_key` / `board_id` | Jira only | Jira adapter |
| `tracker.team` | Linear only (team key) | Linear adapter |
| `tracker.repo` | `owner/name` for GitHub Issues | GitHub adapter |
| `integrations.figma` | `enabled`, `file_url` | designer, frontend |
| `integrations.vercel` | `enabled`, `team`, `project` | devops, QA, status |
| `integrations.supabase` | `enabled`, `staging_project_ref`, `production_project_ref` | backend, devops, hooks |
| `integrations.github_mcp` | `enabled` | everyone (otherwise use the `gh` CLI) |
| `modules.design_intelligence` | `true` = use `ui-ux-pro-max` (optional, installed per project from the plugin's `extras/`; needs Python 3) | designer, frontend, QA |
| `modules.anti_generic_audit` | `true` = use `redesign-existing-projects` checks (optional, installed per project from `extras/`) | designer, frontend, QA |
| `modules.security_review` | `true` = route PRs that hit a trigger in the team-lead's security routing list (outside connections, identity and access, secrets, files and payments, supply chain and deploy) to `security-reviewer`; `false` = QA's security basics only | team-lead, lite flow |
| `gates.plan` / `design` / `release` | `true` = stop for user approval at that gate | team-lead |
| `approvals.agents_commit_feature_branches` | `true` only after the user said yes in setup | dev/devops agents |
| `approvals.agents_push_and_open_prs` | `true` only after the user said yes; otherwise every `git push` / `gh pr create` needs approval (hook enforced) | dev/devops agents, team-lead, hooks |
| `approvals.lead_merges_to_integration` | `true` only after the user said yes; otherwise the team-lead asks before each merge (or batch) | team-lead, team-lite |
| `guard.protect_main_checkout` | `true` / `false` (default): deny changing the branch of the main checkout; for projects whose services run from it | hooks |
| `guard.extra_ask_patterns` | list of regexes; a Bash command matching one needs user approval | hooks |

`approvals.*` change by the measured rules in `trust.md`; the user decides each change.

Rules:
- Production is not always a branch. When it is a VM, a host or a database, describe it in `environments` so the guard knows how it is reached.
- The release gate cannot be turned off in practice: the hooks still ask before production commands even when `gates.release` is `false`.
- Changing the config is a user decision. Agents propose changes in their handoff; `project-setup` applies them.
