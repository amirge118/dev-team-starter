---
name: project-setup
description: "Use to connect a project to the AI dev team or to re-sync it — creates or updates .claude/dev-team.json (tracker, stack pack, commands, branches, integrations, language, gates), the project's .mcp.json entries for the chosen integrations, docs/STATUS.md, docs/LESSONS.md, docs/FRICTION.md and the tracker scaffolding. Trigger on \"set up the dev team for this project\", \"configure the team\", \"change the tracker to Linear\", \"enable Figma for this project\", \"sync the team config\", \"/project-setup\", or Hebrew \"תגדיר את הצוות לפרויקט\", \"הגדרת פרויקט\". Also used by team-lead when a new project has no config. For a repo that already has code, use project-adopt (it calls this skill)."
metadata:
  version: "1.0.0"
---

# Project setup and sync

Makes the generic team fit one project. Everything project-specific ends up in `.claude/dev-team.json`. The plugin's templates are at `<skill-dir>/../../templates/project/`, where `<skill-dir>` is this skill's base directory: `dev-team.json` (the config template) and `mcp/*.json` (one MCP snippet per integration). Field meanings are in `team-playbook` `references/config.md`.

## Mode
- **No `.claude/dev-team.json`:** new setup (steps 1–8).
- **Config exists:** sync. Read it, validate it against the template (unknown or missing keys, `tracker.type` and `stack.pack` values that have no reference file), compare it with `.mcp.json`, `docs/`, `docs/TOOLING.md` and the tracker, and report the drift. Then apply only the changes the user asks for and re-run the affected steps.
  - **Migrating `schema_version` 1 → 2:** keep every existing value; add `stack.layers` (from the scan, confirmed by the user), `environments` (ask), and `commands.security_scan` (`""` until the toolchain step fills it); set `schema_version` to 2; then run step 3a.

## Steps
1. **Tooling check.** Run `references/tooling-check.md` silently. Report only what is missing, one line each. (This covers the team's own tools. The project's toolchain is step 3a.)
2. **Interview.** Ask only what you can't detect. If `project-adopt` passed detected values, confirm them instead of asking again. When the question tool limits questions per call (AskUserQuestion takes at most 4), use these rounds:
   - **Round 1, project:** confirm detected values (name, summary, languages, stack pack, layers, package manager, branches) and the commands.
   - **Round 2, environments and tracker:** environments (which one is production, and how commands reach it, and whether the project has `commands.release` / `commands.release_verify` or devops-engineer should write them), tracker and its identifiers, integrations, modules, mode and gates.
   - **Round 3, git approvals:** the three questions below, each its own question.
   If the user picks an option that needs a value (a repo, a key) but gives none, record `""`, add it to "Open questions" in `docs/STATUS.md`, and don't ask again in the same round.
   - Project name and a one-line summary.
   - `language.user` / `language.docs`.
   - Layers: the technology layers in `stack.layers` (names from `team-playbook` `references/layers/README.md`).
   - Environments: each place the system runs (`local`, `vm`, `container`, `cloud`, `hosting`, `database`), which one is production, and the command patterns that reach it (for example `limactl shell <vm>`, `ssh <host>`). Production is not always a branch.
   - Tracker: `local` (default, no tool needed), `jira`, `linear` or `github`, plus its identifiers. Offer `github` only after checking `git remote get-url origin`; with no remote, say that issues will be drafted in `docs/BACKLOG.md` until a repo exists.
     - Jira: the site and the Scrum project key. The user creates the project; the connector can't.
     - Linear: the team key.
     - GitHub: `owner/repo`.
   - Stack pack: `generic`, or one under `team-playbook/references/stacks/`, and the package manager.
   - Commands: lint / typecheck / test / e2e / build. Suggest them from the stack pack or the manifests and let the user correct them.
   - Branches: the integration branch, and the production branch (the same one is fine).
   - Integrations to enable: Figma, Vercel, Supabase (staging and production project refs), GitHub MCP.
   - Modules: security review (default on); for UI projects, design intelligence (needs Python 3) and anti-generic audit. When the user enables a design module, offer to copy the matching skill from `<skill-dir>/../../extras/` into the project's `.claude/skills/` (it is not loaded by the plugin itself).
   - Gates and default mode (`full` / `lite`).
   - **Git approvals** — ask each one separately and explicitly, default **no**:
     1. "May agents commit on their own feature branches in this project?"
     2. "May agents push feature branches and open PRs without asking each time?"
     3. "May the team-lead merge approved PRs (green CI, QA and security approval) into `<integration branch>` without asking each time?"
     Before asking 2 and 3, tell the user if their own instructions (e.g. a global CLAUDE.md) say standing approvals don't cover pushing or merging — the choice is theirs to make knowingly. Record only a clear "yes" as `true`. Force push and anything touching the production branch are never covered.

   Never ask for tokens, passwords or keys.
3. **Write the config.** Write `.claude/dev-team.json` with exactly this shape (the same as `templates/project/dev-team.json`). Fill in the values, but don't add, rename or drop keys, because the hooks and the other skills read these exact paths. Then validate the JSON (`jq empty` or `python3 -m json.tool`) and show it to the user.
   ```json
   {
     "schema_version": 2,
     "project": { "name": "", "summary": "" },
     "language": { "user": "en", "docs": "en" },
     "mode": { "default": "full" },
     "stack": { "pack": "generic", "layers": [], "package_manager": "" },
     "commands": { "install": "", "lint": "", "typecheck": "", "test": "", "e2e": "", "build": "", "security_scan": "", "release": "", "release_verify": "" },
     "branches": { "integration": "main", "production": "main" },
     "environments": [],
     "tracker": { "type": "local", "site": "", "cloud_id": "", "project_key": "", "board_id": "", "team": "", "repo": "" },
     "integrations": {
       "figma": { "enabled": false, "file_url": "" },
       "vercel": { "enabled": false, "team": "", "project": "" },
       "supabase": { "enabled": false, "staging_project_ref": "", "production_project_ref": "" },
       "github_mcp": { "enabled": false }
     },
     "modules": { "design_intelligence": false, "anti_generic_audit": false, "security_review": true },
     "gates": { "plan": true, "design": true, "release": true },
     "approvals": { "agents_commit_feature_branches": false, "agents_push_and_open_prs": false, "lead_merges_to_integration": false },
     "guard": { "extra_ask_patterns": [] }
   }
   ```
   Allowed values:
   - `mode.default`: `full` or `lite`.
   - `stack.pack`: `generic` or `nextjs-supabase`.
   - `stack.layers`: layer names (see `references/layers/README.md`); a name with no file there is allowed.
   - `environments[]`: `{ "name": "", "kind": "local|vm|container|cloud|hosting|database", "production": false, "access_patterns": [], "notes": "" }`. Every production environment that commands can reach needs at least one `access_pattern` regex, or the guard can't protect it.
   - `tracker.type`: `local`, `jira`, `linear` or `github`.
   - An unknown value goes in as `""`, and you ask the user about it. Never invent a value.
3a. **Toolchain.** Follow `team-playbook` `references/toolchain.md`: candidates per layer, a silent `--version` check, one proposal table to the user, install only what they approve, wire the gate tools into `commands.*`, and write `docs/TOOLING.md`. Do this before the baseline, because the baseline runs these commands.
3b. **Verify skill.** When the project has something to run and no `.claude/skills/verify/SKILL.md`, offer to write one, as `references/verify-skill.md` describes. In an empty project, do this after the first runnable slice instead.
4. **MCP servers.** For each enabled integration, plus the tracker's server (`atlassian` or `linear`), merge its snippet into the project's `.mcp.json`.
   - Create the file if it is missing. Never remove or overwrite an existing server without asking, and show the diff first.
   - Supabase: put `staging_project_ref` in the URL. Never use the production ref.
   - GitHub MCP: before enabling it, check that the token variable is set without printing it: `[ -n "$GITHUB_PERSONAL_ACCESS_TOKEN" ] && echo set`. If it isn't set, leave the server out and say the `gh` CLI will be used.
   - Tell the user to restart the session or open `/mcp` and authenticate the new servers.
5. **Tracker scaffolding** (per the adapter):
   - `local`: create `docs/BACKLOG.md` with `# Backlog` and an empty `## Later` section.
   - `jira`: resolve `cloud_id` (`getAccessibleAtlassianResources`) and `board_id` (`listJiraBoards`), check that an "In Review" status exists, and record both IDs in the config.
   - `linear`: read the team's workflow states and record any renamed states in `docs/STATUS.md`.
   - `github`: this writes to the remote repo, so show the label list and ask first. Then create the `type:*`, `status:*`, `agent:*`, `area:*` and `P0`–`P2` labels with `gh label create --force`. If `tracker.repo` is empty or the user declines, use draft mode (see the GitHub adapter).
6. **Docs.** If `docs/STATUS.md` doesn't exist, create it from `team-playbook` `references/status-template.md`. Create `docs/LESSONS.md` with a `# Lessons` heading if it is missing, and `docs/FRICTION.md` with a `# Friction` heading and the table header `| Date | Area | What bothered the user | Example | Status |`. `docs/TOOLING.md` comes from step 3a.
7. **Standing approvals in CLAUDE.md.** If any git approval is `true`, add (after showing the text) a section to the project's `CLAUDE.md`: `## Standing approvals (granted by the user on <date>)` listing exactly what was granted, in the user's terms, plus "Never: force push, direct push to <integration>/<production>, merging to <production>". Agents and global rules read this as the project's recorded approval.
8. **CLAUDE.md pointer** (ask first). Offer to add a short section to the project's `CLAUDE.md`: "AI dev team config: `.claude/dev-team.json`; status: `docs/STATUS.md`; use `/team-lead` or `/team-lite`." That way sessions without the plugin still find it.
9. **Summary.** In `language.user`: the files written, the integrations enabled and what still needs authentication, secret names the user must set later, and the next step. The next step is `team-lead` for a new product, or `team-lite` for a small change.

Commit nothing yourself. List the files that changed, and let the team-lead or the user commit them (by explicit paths).
