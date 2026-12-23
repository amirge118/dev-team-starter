---
name: project-adopt
description: "Use to bring the AI dev team into an EXISTING codebase (brownfield) — scans the repo read-only, detects stack, commands, branches, CI, tests and integrations, writes the project config via project-setup, records a baseline (what passes and fails today), documents the as-is architecture, runs a baseline security audit and test-gap review, and turns findings into a prioritized backlog before anyone changes code. Trigger on \"adopt this project\", \"onboard the team to this repo\", \"bring the team into my existing app\", \"/project-adopt\", or Hebrew \"תצרף את הצוות לפרויקט הקיים\", \"אימוץ פרויקט קיים\". For an empty/new project use project-setup instead."
metadata:
  version: "1.0.0"
---

# Adopt an existing project

Goal: the team understands the code as it is before touching it. **Adoption changes no application code**: no refactors, reformatting, dependency upgrades or CI edits. Those become backlog items. Load `team-playbook` first.

## 1. Read-only scan
Collect evidence, and note the file each fact came from:
- Git: `git status`, the default branch, remote branches (`git branch -r`), recent `git log --oneline -20`, and whether release/production branches or tags exist.
- Languages and manifests: `package.json` (with its scripts and lockfile → package manager), `pyproject.toml`/`requirements*.txt`, `go.mod`, `Cargo.toml`, `pom.xml`/`build.gradle`, `Gemfile`, `composer.json`.
- Framework and runtime versions. Deployment config: `vercel.json`, `Dockerfile`, `fly.toml`, `netlify.toml`, `render.yaml`, k8s or terraform folders.
- Data: migration folders (`supabase/migrations`, `prisma/`, `alembic/`, `db/migrate`), and the ORM.
- Quality: test folders and framework, coverage config, linters and formatters, CI workflows in `.github/workflows`.
- Docs and agent instructions: README, `docs/`, `CLAUDE.md`, `AGENTS.md`, `.env.example`. Read `.env*` file **names** only, never their values.
- UI: framework, styling method, design tokens, and whether there's a design file.
- Present integrations: Supabase/Vercel/Figma references, and the issue tracker (look for key patterns in branch names and commits, e.g. `ABC-123`).
- Layers: map what you found to layer names (`team-playbook` `references/layers/README.md`), including infrastructure such as shell scripts, systemd units, firewall or proxy configs.
- Environments: where the system runs today (laptop, VM, container host, cloud, hosting, managed database), which one is production, and how commands reach it (`ssh`, `limactl`, `kubectl`, a deploy CLI). Read runbooks and deploy scripts for this. Production is often not a branch.
- Working tree: if `git status` shows uncommitted or untracked code, record it as a finding. Agents with `isolation: worktree` only see the committed `HEAD`, so step 4 must account for it.

## 2. Config
Pre-fill a config from the scan. Use the exact schema shown in `project-setup` step 3 (load that skill to see it), and don't invent keys:
- `stack.pack` (`nextjs-supabase` if it matches, otherwise `generic`), and `stack.layers` from the scan;
- `environments` from the scan, each with `access_patterns` for the production one;
- `commands.*` from the real scripts;
- `branches.*` from what exists;
- the integrations that were detected.

Then run `project-setup`, including its toolchain step (3a). Pass it the detected values so it only asks the user what is still unknown.

## 3. Baseline
Run each non-empty command in `commands.*` once, including `security_scan`, so that the run leaves no files in the tree: Python with `-B` (`PYTHONDONTWRITEBYTECODE` is ignored under `-I`), no auto-fix flags. Check `git status` before and after.
- If dependencies aren't installed, ask before running `commands.install`.
- Never run a check against an environment marked `production` as part of the baseline. List those checks as not-run, with the reason.
- Record each result in `docs/STATUS.md` under a `## Baseline (<date>)` heading: the command, pass/fail/not-run, and for failures the first failing line.
- Do not fix anything. A failing baseline is a finding, not a blocker.

## 4. Parallel reviews (Agent tool, briefs per `team-lead` section 2)
No tracker issues exist yet, so the briefs say "adoption, no issue key". If the working tree has uncommitted code (step 1), every brief gives the absolute path of the main checkout and tells the agent to read from there. qa-engineer runs in a worktree that only holds `HEAD`. Reviewers write nothing except the files named below.
- **software-architect:** writes `docs/ARCHITECTURE.md` describing the system as it is (not a redesign), and `docs/adr/0000-existing-stack.md` recording the inherited choices. If the repo already has ADRs, the new one links them and does not renumber them. It lists tech-debt candidates with evidence.
- **security-reviewer:** runs a baseline audit (read-only). You save its report to `docs/SECURITY_BASELINE.md`, redacted.
- **qa-engineer:** reviews test gaps (critical flows with no tests, false-green tests, skipped tests, flaky CI). It returns the report in its handoff, and you write `docs/TEST_PLAN.md` from it.
- **ux-ui-designer** (only for a UI project with `modules.anti_generic_audit` on): an audit-only pass that writes a "Redesign audit" section in `docs/DESIGN.md`, with no changes.

## 5. Backlog
Before a critical or high finding becomes a P0 item, confirm it yourself: reproduce it outside the repo (a temp dir), or confirm it by reading the cited lines. Mark each one "confirmed by lead" or "unverified". Check that each report's counts match its table, and note any mismatch instead of picking one.

Turn the findings into tracker items, per the adapter. Don't fix them yet. If the tracker can't take writes yet (no repo, or the user declined remote writes), draft the items in `docs/BACKLOG.md` per the adapter's draft mode.
- Security: critical/high → P0, medium → P1.
- Failing baseline checks → P0/P1 bugs.
- Test gaps on critical flows → P1.
- Tech debt → P2.
- A layer with no verification tool, or a tool the user deferred → P2 "toolchain gap" item, unless a high-risk flow depends on it (then P1).

Each item gets evidence (`file:line` or command output), an owner label and the work item card from `team-playbook` `references/planning.md`.

## 6. Adoption gate
Send the user, in `language.user`:
- the detected stack, layers, environments and config;
- the toolchain table (`docs/TOOLING.md`): what is installed, wired, deferred;
- the baseline table;
- the top 5 risks;
- the backlog that was created;
- a suggested first sprint, as milestones per `team-playbook` `references/planning.md` (hardening milestones grouped by what they protect, not one "Foundations" bucket).

Wait for the user's confirmation before any code change. Offer to put the adoption files (config, `.mcp.json`, docs) on a branch `chore/adopt-dev-team` with a PR. Commit them only if the user says yes, staging them by explicit paths.

After the gate, continue with `team-lead` (sprint planning) or `team-lite` (single fixes).
