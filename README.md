# dev-team-starter

[![CI](https://github.com/amirge118/dev-team-starter/actions/workflows/ci.yml/badge.svg)](https://github.com/amirge118/dev-team-starter/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

A generic AI software team for Claude Code. Each project tailors it through one file, `.claude/dev-team.json`. The plugin itself holds no project facts: no tracker site, keys, stack, branches or language are hard-coded.

## Toolchain first: the principle behind every project
**Goal:** every project runs on a toolchain chosen deliberately, per technology layer, before the team builds or reviews anything. That covers languages, infrastructure, databases, CI and security.

**Reason:** the team's output is only as trustworthy as the checks it can run. Agents work with what is installed and configured. Without a chosen toolchain they fall back to reading code, and whole layers go unverified without anyone noticing. In the first real adoption, no shell linter or image scanner existed, and nobody checked the firewall config. The security review was a careful reading and nothing more.

**How:** the plugin holds the method (`skills/team-playbook/references/toolchain.md`) and a short catalog per layer (`references/layers/`). Each project records its own choices in `docs/TOOLING.md` and wires the gating tools into `commands.*`. Discovery runs at setup or adoption, and again when an ADR adds a technology. The session-start hook flags a layer that appears in the repo but isn't declared. Installing a tool always needs the user's approval.

## Components

| Kind | Name | Role |
|---|---|---|
| Skill | `team-lead` | Main session as Team Lead: stages, gates, sprints, delegation, review, merge |
| Skill | `team-lite` | Fast path for small changes: one item → one dev → QA (+ security) → merge |
| Skill | `team-status` | Read-only progress report from the configured tracker, GitHub and deployments |
| Skill | `team-health` | Every few days: approval waits, items that keep failing review or never merge, rising agent cost and time, and which approvals the data allows to open |
| Skill | `team-weekly` | Once a week, only when you type `/team-weekly`: this week against the last one, up to three improvements based on what reviewers rejected, and whether the earlier ones helped |
| Skill | `project-setup` | Creates or syncs `.claude/dev-team.json`, the project `.mcp.json`, `docs/STATUS.md` and tracker scaffolding |
| Skill | `project-adopt` | Onboards an existing codebase: read-only scan, baseline, as-is architecture, security and test audits, backlog |
| Skill | `team-playbook` | Shared rules, the config reference, adapters (`trackers/`, `integrations/`, `stacks/`) and templates |
| Extras (not loaded) | `extras/ui-ux-pro-max`, `extras/redesign-existing-projects` | Optional design skills, installed per UI project (see `extras/README.md`) |
| Agents | `product-manager`, `software-architect`, `ux-ui-designer` | Planning and design (`opus`) |
| Agents | `frontend-developer`, `backend-developer`, `qa-engineer` | Build and test (`sonnet`, each in its own git worktree; work that still fails after two rounds gets one run on `opus` before the lead asks the user) |
| Agent | `security-reviewer` | Read-only security review, only for PRs that cross a trust boundary (`sonnet`; the lead escalates to `opus` for auth, access-rule and baseline reviews; tools limited to Read/Grep/Glob/Bash) |
| Agent | `scout` | Cheap read-only lookups for the team-lead (Haiku, low effort, no CLAUDE.md): one question, a short answer with file paths |
| Agent | `devops-engineer` | Repo, CI/CD, environments, releases (`sonnet`) |
| Hooks | `hooks/hooks.json` | Safety guard, secret scan on commit, config-drift report at session start, live log of agents, approval waits and handoffs |
| Tools | `tools/insights/` | Reads the Claude Code transcripts of projects that use the plugin: approval prompts, blockers, time and cost per session and agent (see `docs/IMPROVEMENT_PLAN.md`). `health.py` compares the last days with the two weeks before; `live.py` shows what runs and waits now; `daily.py` and `weekly.py` write one-page reports in Hebrew |
| Evals | `evals/` | Eight routing and behavior cases for `claude plugin eval` |

## Per-project adaptation
1. Install or load the plugin, open the project, and run `/project-setup` (new project) or `/project-adopt` (existing code).
2. The skill asks only what it can't detect, then writes:
   - `.claude/dev-team.json`: tracker, stack pack, commands, branches, integrations, modules, gates and language (see `skills/team-playbook/references/config.md`);
   - `.mcp.json`: only the MCP servers the project enabled, from `templates/project/mcp/`;
   - `docs/STATUS.md`, `docs/LESSONS.md`, `docs/FRICTION.md`, and `docs/BACKLOG.md` when the local tracker is used;
   - `.claude/skills/verify/SKILL.md`, if you accept the offer: how to see a change work in this project's running app. The developers and QA follow it.
3. Every session start, the hook prints the active config and any drift, such as an integration that is enabled but missing from `.mcp.json`. Run `/project-setup` again to sync.

### Options per project
| Area | Options |
|---|---|
| Tracker | `local` (default, `docs/BACKLOG.md`), `jira`, `linear`, `github` |
| Stack pack | `generic`, `nextjs-supabase`; add more in `references/stacks/` + `templates/stacks/` |
| Layers | `stack.layers`: `shell`, `python`, `node-typescript`, `postgres`, `docker`, `linux-host`, `github-actions` (catalog in `references/layers/`); any other name is allowed and researched |
| Toolchain | per project in `docs/TOOLING.md`; gate tools in `commands.lint`/`typecheck`/`test`/`e2e`/`build`/`security_scan` |
| Environments | `environments`: where the system runs and which one is production, with `access_patterns` the guard asks on (for production that is a VM, host or database, not a branch) |
| Integrations | Figma, Vercel, Supabase (MCP scoped to the staging project), GitHub MCP (optional; `gh` CLI is the default) |
| Modules | security review (on); design intelligence and anti-generic audit (off; need the extras installed in the project) |
| Git approvals | `approvals.*`: commit, push/PR and merge are **off by default** and turned on only by the user's explicit answer in setup (recorded in the project `CLAUDE.md`, enforced by the hook) |
| Gates | plan, design, release (production commands still need approval through the hooks) |
| Language | `language.user` for chat, `language.docs` for docs. Code, commits, PRs and reviews are always English |

## Skills vs agents
Agents do the specialist work in their own context; a subagent cannot start other agents. The skills are the parts that must run in the main session: orchestration (`team-lead`, `team-lite`), onboarding (`project-setup`, `project-adopt`) and the read-only report (`team-status`). `team-playbook` is preloaded into every agent so shared rules are written once. The build loop, the review-readiness step and the Definition of Done table are written into the playbook (sections 3a and 5), so the team works the same with or without your own skills. Only the security-reviewer and the architect also use matching skills when they are installed.

## Hooks
- **PreToolUse guard** (`hooks/scripts/guard.py`): **asks** before production and destructive actions, and **denies** commits and pushes that contain likely secrets, and commits of `.env` files.
  - Production and destructive actions include: force push, direct push to the integration or production branch, `git reset --hard`, `vercel --prod`/promote/rollback/domains, `supabase db push`, any command or MCP call that names the production Supabase ref, destructive SQL through a DB client or MCP, and repo, release or secret deletion.
  - The commit check uses gitleaks when it is installed and built-in patterns otherwise.
  - A push is denied when any commit it would publish contains a likely secret, including one removed in a later commit, because CI scans the history.
  - The checks follow `cd <dir> &&`, `git -C <dir>` and literal shell variables, so commands that act on a git worktree are checked there. `bash -c '...'` and computed paths are not followed.
  - `guard.protect_main_checkout: true` (off by default) denies changing the branch of the main checkout, for projects whose services run from it. Worktrees, restoring files and returning to the integration or production branch stay allowed.
  - Projects can add regexes in `guard.extra_ask_patterns`.
  - Commands that match a production environment's `access_patterns` need approval.
  - With a project config, `git commit` needs approval unless `approvals.agents_commit_feature_branches` is true. Heredoc bodies that are only written to a file don't count as commands.
  - The secret check names only the files whose added lines matched, and ignores env references such as `os.environ/NAME`.
- **SessionStart** (`hooks/scripts/session_start.py`): config summary plus drift report, or a pointer to setup when the config is missing. The report covers:
  - a v1 config that needs migrating;
  - layers present in the repo but not in `stack.layers`;
  - a missing `docs/TOOLING.md`;
  - a github tracker with no repo;
  - a production environment without `commands.release_verify`, and a local backlog over 60 KB;
  - a reminder when the team health check hasn't run for 3 days.
- **Live log** (`hooks/scripts/team_log.py`), only in projects with a team config:
  - Records when an agent starts and ends, and how long each approval prompt waited, without the run time of the command. It stores the kind of command, not the command.
  - Checks that a team agent ends with a complete `handoff` block (playbook section 3b), sends it back once if not, and stores the full report per item, so the next agent reads the original instead of a summary. A review that requests changes must also name its causes, which the health check counts.
  - Shows a desktop notification when a prompt is still open after 5 and after 30 minutes (macOS, or `notify-send` on Linux). A long command that was already approved looks the same until it ends.
  - Writes to `~/.dev-team-insights/live/` on this computer, readable by you alone. Nothing is sent anywhere. Delete the folder to clear it.
- Requires `python3`. If Python is missing or the script errors, the hooks fail open with a message on stderr; they never block every tool.
- Tests: `python3 -I -B hooks/tests/test_hooks.py` and `python3 -I -B hooks/tests/test_team_log.py`.

## Evals
```bash
claude plugin eval ./dev-team-starter --scaffold --runs 1 --no-publish
```
- `--scaffold` is needed because six cases build a fixture repo with `scaffold.sh`.
- `roadmap-slices` writes a file, so run it with `--allow-tools Write Edit`. Without that it fails whatever the plugin does.
- Each run is a real Claude session billed to your account. Start with `--case <name> --runs 1`, and use `--max-cost-usd` for a hard ceiling.
- Cases: new project → setup, lite mode for a typo fix, adopting an existing repo, Hebrew status from the local backlog, security routing before merge, no security review for an internal-only change, a roadmap that stands up a slice first and widens it (`roadmap-slices`, runs agents, so it costs more), and a negative case (an unrelated question doesn't trigger team skills).

## Requirements
- Git, the GitHub CLI (`gh auth login`), Python 3. gitleaks is optional.
- Claude Code 2.1.355 or later for the newest models: the agents name the `opus`, `sonnet` and `haiku` aliases, which older versions resolve to older models (2.1.331 resolves them to the 5.5 generation and rejects the 5.6 model IDs). Run `claude update`.
- Permission mode `auto` is recommended. `bypassPermissions` is meant only for isolated containers and VMs. `/project-setup` explains the `autoMode` settings.
- The runtime of whatever stack the project uses.
- MCP servers only for the integrations a project enables. The user authenticates each one with `/mcp`.
- Agents never ask for secrets in chat. Secret **names** are listed, and the user sets the values (`gh secret set`, hosting dashboard).

## Known limits
- The hooks are a safety net, not a sandbox: they match command text. GitHub branch protection and protected Environments remain the real enforcement for production.
- Worktree isolation needs a git repository with at least one commit, so on a brand-new project the devops bootstrap runs first. A worktree holds only the committed `HEAD`. During adoption of a repo with uncommitted code, reviewers read the main checkout by absolute path.
- Config schema 2 adds `stack.layers`, `environments` and `commands.security_scan`. v1 configs keep working; the session hook flags them and `project-setup` (sync) migrates them.
- Layer detection at session start is a shallow file-name scan (depth 4, at most 5,000 files). It is a hint only; the user decides in `project-setup`.
- MCP tool names differ between connector versions; the adapters tell agents to inspect schemas instead of guessing.

## License

[MIT](LICENSE). The optional skills in `extras/` are third-party work under their own MIT licenses; see [extras/README.md](extras/README.md).
