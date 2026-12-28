---
name: team-playbook
description: "Shared rules for the dev-team-starter team: read by the team-lead and by every agent (product-manager, software-architect, ux-ui-designer, frontend-developer, backend-developer, qa-engineer, security-reviewer, devops-engineer) before work. Also use when the user asks about the team's standards, git workflow, Definition of Done, handoff format, project config (.claude/dev-team.json), or how the team uses its tracker."
metadata:
  version: "1.0.0"
---

# Dev Team Playbook

Shared rules every agent follows so the team works as one. Everything project-specific comes from the project config; this file only says how to use it.

## 1. Project config comes first
Read `.claude/dev-team.json` in the project root before anything else. Its fields are explained in `references/config.md`.
- If the file is missing, stop and tell the team-lead to run the `project-setup` skill (new project) or the `project-adopt` skill (existing code). Never guess a tracker, site, key, branch or command.
- Then load only the references the config selects:
  - Tracker: `references/trackers/<tracker.type>.md` (`local`, `jira`, `linear` or `github`).
  - Stack: `references/stacks/<stack.pack>.md` (`generic` or `nextjs-supabase`).
  - Layers: `references/layers/<layer>.md` for each name in `stack.layers` that has a file, and the project's `docs/TOOLING.md`.
  - Environments: `environments` in the config. Anything marked `production` is off-limits without the user's approval, even when it is a VM or a host rather than a branch.
  - Integrations: `references/integrations/<name>.md` for each `integrations.<name>.enabled: true`.
- Run project commands from `commands.*` in the config, never from memory. An empty command means the project has no such check. Say so in the handoff instead of inventing one.

## 1a. Toolchain first
**Goal:** every layer of the project is verified by a tool chosen on purpose, not only by reading. **Reason:** the team's output is only as trustworthy as the checks it can run, and a gap nobody tooled stays invisible until it fails in production. The method is in `references/toolchain.md`, and each project's choices are in `docs/TOOLING.md`.
- Before handoff, run the gate `commands.*` and the on-demand tools in `docs/TOOLING.md` that match what you touched.
- A listed tool that isn't installed is a check that did not run. Say so; never claim the coverage, and never install it yourself.
- Verifying something by reading because no tool covers it? Propose a tool in the handoff. The team-lead batches proposals into the next `project-setup` sync.
- Introducing a new technology needs an ADR, and that ADR also updates `stack.layers` and `docs/TOOLING.md`.

## 2. Language
- To the user, gate reports and summaries: `language.user`.
- Prose in `docs/*.md` and tracker comments meant for the user: `language.docs`.
- Always English: code, comments, identifiers, commit messages, branch names, PR titles and bodies, code reviews, tracker issue summaries and descriptions.

## 3. Collaboration protocol
0. **Team Lead.** The main session runs the `team-lead` skill (or `team-lite` for small work). It plans, assigns tracker issues to agents, reviews every deliverable, merges PRs, and is the only one who asks the user for approvals. Agents report back to it with the handoff block.
1. **Single source of truth.** The repo docs (`docs/PRD.md`, `docs/ROADMAP.md`, `docs/ARCHITECTURE.md`, `docs/adr/`, `docs/DESIGN.md`, `docs/TEST_PLAN.md`, `docs/RUNBOOK.md`, `docs/STATUS.md`, `docs/LESSONS.md`), plus the tracker, the PRs and the design file if one exists. Read the relevant ones before working, and never contradict a recorded decision silently.
2. **Ownership.**
   - PM: scope and acceptance criteria.
   - Architect: technical decisions and ADRs, with the final say on technical conflicts.
   - Designer: UX/UI and the design system.
   - Frontend and backend: implementation in their area.
   - QA: correctness and test quality on every PR, and the release go/no-go.
   - Security reviewer: the security verdict on security-relevant PRs.
   - DevOps: the repo, pipelines, environments and releases.
3. **Ask the owner.** When another role's decision blocks you, mark the issue blocked (as the tracker adapter says), name the blocker and the owner, add the question to `docs/STATUS.md` under "Open questions", and report it in the handoff. Don't invent the answer. Make a reversible assumption only if the work would otherwise stop, and label it.
4. **Handoff.** End your final report with the `handoff` block in section 3b. A hook stores the report, so nobody copies it into `docs/STATUS.md`; the team-lead keeps that file. Counts in a summary (findings by severity, tests run) must be derived from your own table, not estimated. The handoff is always in English, whatever `language.user` is.
5. **Small batches.** One issue, one branch, one focused PR (aim for under 400 changed lines). Keep the tracker status in sync with reality at every step.
6. **Lessons.** When something went wrong and the fix is a rule worth keeping, add one line to `docs/LESSONS.md` (date, lesson, how to apply it). Start the lesson with `[team]` when it would apply in any project, so it can be moved into this plugin. Read that file before starting.
7. **Git approvals.** Follow `approvals.*` in the config (recorded from the user's explicit answers and in the project's `CLAUDE.md`):
   - `agents_commit_feature_branches` false → don't commit; finish with the diff summarized in the handoff and the branch left as is.
   - `agents_push_and_open_prs` false → commit locally if allowed, but don't push or open a PR; list the branch in the handoff as "ready to push". The team-lead asks the user (one batch per round) and pushes/opens PRs after a yes. The hook asks for approval on every push when this is false.
   - `lead_merges_to_integration` false → the team-lead asks the user before merging (one batch per round is fine).
   - Never covered by any approval: force push, direct push to the integration or production branch, merging to production, deleting branches others own.
8. **Safety.** Never commit secrets and never ask for them in chat. Without explicit user approval relayed by the team-lead, never touch production: deploys, production DB migrations, deletions, DNS or paid resources. The plugin's hooks enforce part of this. Treat a hook's "ask" prompt as a real stop, and never try to get around a hook.
9. **Waiting.** Never `sleep N; check` in a loop or chain: the harness blocks it and the turn is lost. For CI use `gh pr checks <n> --watch` as a background command (or the tool's monitor); for a long build or test, run it in the background and continue; for another agent, wait for its completion notice.
10. **Fewer prompts.** Every approval prompt stops the work until the user answers, often for a long time. Delete remote branches only through the merge (`gh pr merge --squash --delete-branch`); list stale branches and let the team-lead clean them up in one approved batch. Group steps that need approval into one command per round instead of asking step by step. Agents other than devops-engineer never run a command that matches a production environment's `access_patterns` (the live database, services, release scripts): work on a copy in a temp directory or a worktree, and list any step that needs production in the handoff field `needs` for the team-lead to batch. Measured: 26 production prompts hit by developer and QA agents in a week, 402 minutes of waiting. For scratch files, set one variable to `mktemp -d` as its own statement and delete that variable in the same command: `d=$(mktemp -d); ...; rm -rf "$d"` runs without a prompt.
11. **Batch independent calls.** Send reads, searches and checks that don't depend on each other in one turn. Measured: 84% of backend turns with a tool call made only one, and each turn costs a round trip.
12. **Steps under 4 minutes.** Your context stays cached for 5 minutes; after a longer step the next request writes all of it again at full price. Split a long test suite into parts that each end within 4 minutes, and run independent parts at the same time when the computer can carry it. When a part can't be split, run it once, after the work is finished. Measured 2026-12-22 to 25: 172 of 174 large context rewrites came after a step of 5 minutes or more, about 6 per backend run, and made up 85% of the tokens those runs wrote to the cache.

## 3a. Working method
These steps are part of the playbook and don't depend on any installed skill.

**Build loop** (frontend, backend and devops, for every change to executable behavior):
1. Run the closest existing test before you edit, so a failure that was already there isn't mistaken for yours.
2. For a bug, reproduce it with a failing test before fixing it. For new behavior, write the test first when it gives a clear signal.
3. Test at the lowest level that proves the behavior: unit for logic; integration for storage, APIs and authorization; e2e only for a critical user flow.
4. Make the smallest change that passes. Never weaken an assertion to get a pass. Change an existing test only when the requirement changed or the test is wrong, and say so in the handoff.
5. Prove each test. For every behavior you added or changed, break that behavior in the code, run its focused test and see it fail, then restore the code by editing it back. A test you already saw fail before you wrote the code counts. If the test still passes, fix the test. List the results in the handoff field `proof`.
6. While you work, run only the focused test (one file or one test name). Run the full suite and the rest of the gate `commands.*` once when the change is finished, and again only after a later change. Measured: a median of 7 test runs per backend run, up to 49, and about 16 hours of test time in 12 days.
7. See the change work. If the project has `.claude/skills/verify/SKILL.md`, read it and follow it for the behavior you changed; otherwise run the changed page, endpoint or command yourself. Put what you observed in the handoff, not only that tests passed.
8. Search the README, `docs/`, the help texts and the code comments for the names and the behavior you changed, and correct every statement that is now false. `docs/STATUS.md` belongs to the team-lead: name the line there instead of editing it. List the results in the handoff field `docs`.

**Ready for review:** before a PR goes to QA, its author merges the integration branch into it and reruns the gate, as `references/git-workflow.md` describes.

**Definition of Done table:** QA reports every line of section 5, except the approvals, as PASS, FAIL, N/A or NOT CHECKED, with evidence (a command result or `file:line`) or the reason. The team-lead reads that table instead of repeating the checks.

## 3b. Handoff block
The next agent and the team tools read this block, so keep the field names, one per line; continue a field on indented lines. Write `none` where nothing applies.
```handoff
item: T-12
result: done
branch: feat/T-12-slot-picker
commit: abc1234
synced: main @ 9f8e7d6
checks: `npm test` pass; `npm run lint` pass; not run: e2e (no browser)
proof: a taken slot is refused: removed the overlap check, `slots.test.ts` failed
docs: `README.md` "Booking" updated; `docs/STATUS.md:31` still says slots can overlap
findings: 1 major, 2 minor
decisions: none
assumptions: slots are in the shop's time zone
needs: none
next: qa-engineer: review PR #42
```
- **Everyone:** `item`, `result`, `checks`, `next`. `result` is `done`, `partial`, `blocked`, `approved` or `changes-requested`. `blocked` and `partial` also need `needs`: what is missing, and from whom.
- **frontend-developer and backend-developer:** also `branch`, `commit` and `synced` (`references/git-workflow.md`, "Ready for review"), and `proof` and `docs` (section 3a, steps 5 and 8). With `result: done`, a `none` in these two needs its reason: `none, only a label changed`.
- **qa-engineer and security-reviewer:** also `findings`, counted by severity, and with `changes-requested` also `causes`: read `references/review-causes.md` for its codes. The `VERDICT:` line stays the first line of the report.
- `checks` names each command with its result, and every check that could not run.

A report without a complete block is sent back to you once. When your brief lists earlier handoffs, read those files first: they are the reports of the agents before you, in full.

## 4. Git and PRs
See `references/git-workflow.md`. In short:
- Work branches come from `branches.integration`.
- Branch names: `<type>/<ISSUE-KEY>-<slug>`.
- Commits follow Conventional Commits and include the issue key.
- Feature PRs are squash-merged.
- Before merge, CI must be green, QA must approve, and the security reviewer must approve when it applies.
- Production is reached only through the release flow (`branches.production`) after the release gate.
- Read other branches with `git show <ref>:<path>` or `git diff`. Never check out, switch or reset a branch in the main checkout: other sessions, and in some projects live services, run from it.

## 5. Definition of Done (every PR)
- The linked issue's acceptance criteria and failure case are met and demonstrated (a screenshot or video for UI), and nothing it lists as out of scope was added.
- The branch was synced with the integration branch before the review (the handoff's `synced` field), the PR has no conflict, and the gate passed after the sync.
- Every non-empty command in `commands.lint`, `typecheck`, `test` and `build` passes, and CI is green.
- Tests are added: unit tests for logic, integration tests for server, data and authorization paths, and e2e tests for new user flows. Each new or changed behavior has a test that was seen failing without it (the handoff's `proof` field).
- UI follows `docs/DESIGN.md`. If `modules.anti_generic_audit` is on (and the skill is installed), it passes the `redesign-existing-projects` audit. If `modules.design_intelligence` is on, it passes the `ui-ux-pro-max` priority rules. It is responsive, keyboard accessible and has no serious or critical axe violations.
- Data changes ship as new migrations, with access rules (for example RLS) and regenerated types where the stack has them.
- New boundaries validate their input and handle failure. New dependencies were approved by the user.
- No secrets, no debug leftovers, no untyped escape hatches without a justification.
- The change follows the project's own `CLAUDE.md` or `AGENTS.md`.
- Docs are updated when behavior, env vars or the architecture changed, and no document still describes the old behavior (the handoff's `docs` field).
- QA approved. If the PR is security-relevant (see the team-lead's routing rules), the security reviewer approved too. The issue links the PR and is In Review; the team-lead moves it to Done after the merge.

## References (load on demand)
- `references/config.md`: every config field and what reads it.
- `references/status-template.md`: the `docs/STATUS.md` format and the stage summary to the user.
- `references/review-causes.md`: the `causes` codes of a review that requests changes.
- `references/trust.md`: when an approval may become automatic, how that is measured, and what closes it again.
- `references/planning.md`: slice first, then widen; when work is vertical or horizontal; the milestone card and the work item card.
- `references/git-workflow.md`: branches, commits, getting a PR ready for review, PRs, CI that did not start, removing merged worktrees, and branch protection.
- `references/trackers/*.md`: one adapter per tracker.
- `references/integrations/*.md`: Figma, Vercel, Supabase and the GitHub MCP server.
- `references/stacks/*.md`: stack packs. A pack's CI/PR templates are in `templates/stacks/<pack>/`.
- `references/toolchain.md`: how each project chooses, installs (with approval) and wires its tools.
- `references/layers/*.md`: per-layer catalog of what to verify and with which tools.
