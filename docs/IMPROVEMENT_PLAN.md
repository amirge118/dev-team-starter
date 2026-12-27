# Improvement plan: evidence first, one change at a time

Status (2026-12-27): plugin 1.17.0. Applied: P1–P5, P8–P34, B1–B3; P7 closed (2026-12-15). Running: E1 agents on Opus vs Sonnet in Her (from 2026-12-20), E2 lead on Sonnet in jobOps (barely ran: 1 of 11 sessions). Last checkpoint: `docs/findings/2026-12-20-checkpoint.md`.

## Next checkpoint: milestones and planning (added 2026-12-12, user request)
Check in every project that planned after plugin 1.4.0 (jobOps T-35/T-56 roadmap, Her, any new project):
1. **Roadmap shape** (`docs/ROADMAP.md` or the backlog): every milestone has the card from `skills/team-playbook/references/planning.md` (kind, stands when, demo, builds on, in, out on purpose, exit criteria, items); M1 is a walking skeleton; horizontal milestones name the slice they unblock or protect; no "Foundations: A, B and C" buckets; each sprint serves one milestone.
2. **Planning cost** (P17 hybrid): planning runs per milestone and their cost (report section 5 and 7, M13); a full pass happens once and later runs are short deltas. Compare M13 (baseline 22%) per milestone.
3. **Quality guard:** Q3 rework (baseline 18%, corrected rule) and Q1 first-pass approval (67%) did not get worse; run with `--github`.
4. **Stage summaries:** gate and sprint summaries use the seven parts (`references/status-template.md`).
5. **Friction:** open rows in area `planning` or `summaries` in each project's `docs/FRICTION.md`.
7. **E1 agents on Opus (Her):** compare `agents.csv` rows with `E1 opus:` vs `E1 sonnet:` descriptions: cost per merged item, review rounds, first-pass approval.
6. **E2 lead on Sonnet (jobOps):** run once with `--lead-model sonnet` and once with `--lead-model opus` (same `--started-since`), and compare lead cost per merged item, Q1, Q3, M7 and the user's friction rows. Stop the trial early if Q3 rises or the friction log records lead mistakes.
8. **Evals:** run the suite at every plugin version, `roadmap-slices` with `--allow-tools Write Edit`. Repeat `new-project-routes-to-setup` with at least 5 runs per version (open question in `docs/findings/2026-12-22-skill-use.md`).
9. **Self-contained agents (P23):** QA reports with a full Definition of Done table; QA rejections caused by conflicts (3 of 11 before); items with a failure case and an out-of-scope line; cost per QA run, which the table may raise. Compare only sessions on the same model generation (C1).
10. **Friction and lessons:** run the collect command in `docs/FRICTION_LOG.md`; move `[team]` lessons into the plugin. If the friction files are still empty, ask the user directly.
11. **Escalation and full QA findings (P24):** runs described `escalated opus:`: how many, their cost, and how many ended in an approved PR without the user. Leave these items out of both arms of E1. Q3 rework against review rounds and cost per QA run: if rounds or cost rise and Q3 doesn't fall, remove the "report every issue" rule. Count `Explore` and `general-purpose` runs on Opus (should be 0).
12. **See the change work, and cleanup (P25):** projects with a `verify` skill; handoffs that say what was observed; merged worktrees left per project; sessions in `bypassPermissions`.
13. **Tracking, approvals and agent cost (P26–P29), from 2027-01-01:** run `/team-health --days 7`. Expect: fewer delete prompts from the user's guard; 90% of handoffs complete; exact waits in the live log; context rewrites per backend run below 2 (4.3 now); projects that release have `commands.release_verify`. Baseline: `docs/findings/2026-12-25-tracking-and-approvals.md`.
Command: `GH_TOKEN=$(gh auth token --user amirge118) python3 -I -B tools/insights/insights.py --project ... --started-since 2026-12-12 --github --baseline docs/findings/2026-12-09-baseline-metrics.json`. Record the result in `docs/findings/<date>-checkpoint.md`.

## Goal
Improve the plugin from measured evidence, not impressions. The user's priorities, in order:
1. Fewer approval prompts that add no protection.
2. Know what blocks the team.
3. Know whether time and cost are on the right track, and what data is missing.

## Method
1. **Measure**: run `tools/insights/insights.py` over the projects that use the plugin.
2. **Record**: copy aggregates with confidence levels to `docs/findings/<date>-*.md` (never raw run output).
3. **Decide**: the user picks 1–3 findings to act on.
4. **Change**: one hypothesis per change; a failing test or eval first where possible; bump the plugin version.
5. **Re-measure**: rerun with `--since <release date>` after real use and compare against the baseline.

Do not increase parallelism (more sessions or agents per project) until approval waits (B1) drop:
more parallel work today means more agents stopped on prompts.

## Metrics (baseline: `docs/findings/2026-12-09-baseline.md`)

| Metric | Baseline | Direction |
|---|---|---|
| M1 Hook approval prompts in plugin sessions | 88 in 6 sessions (47 global guard + 41 plugin guard) | down |
| M2 Share of prompts approved | 130 / 131 | a rule approved ~100% of the time is a candidate to narrow |
| M3 Prompts waiting > 10 min | 34 | down |
| M4 Plugin-guard prompts that matched only heredoc/quoted text | about 10 / 41 | 0 |
| M5 Harness-blocked `sleep` polling | 11 | 0 |
| M6 Cost of plugin sessions; lead vs agents share | $158.81 / 6 sessions; 56% / 44% | down per merged item |
| M7 Review rounds per item; CHANGES REQUESTED rate | see findings D8 | track, judge with quality data |
| M8 Lead requests above 250k context | 301 / 746 (40%) | down |
| M9 Lead call mix: orchestration share | 8%–63% per session | up |
| M10 Agent cost per merged item (median) | $1.57 (21 items) | down, without more reverts |
| M11 Security reviews with a named trigger; share on opus | 0 / 18; 18 / 18 | all named; opus only for high-risk |
| M12 Lead cache rewrites: share of lead cost; per session | 39%; 2.3 (2026-12-10 to 12-12) | down |
| M13 Planning agents (PM, architect, designer): share of total cost; runs | 22%; 10 (2026-12-10 to 12-12) | down per milestone, without more rework (Q3) |
| M14 Parallelism: median max agents at once; agent time in parallel | 4; 75% | up only while Q1–Q4 hold |
| Q1 First-pass approval: reviewed items whose first verdict is APPROVED | 67% | up |
| Q2 Reverted PRs (GitHub, `--github`) | 0 of 48 merged | down |
| Q3 Rework: PRs followed within 7 days by a `fix` PR on the same code files (docs, tests and files changed by 4+ PRs ignored) | 18% (2026-12-12 to 14; the earlier 14.6% used the old rule) | down |
| Q4 Failing CI runs on the default branch after merge | 4.2% | down |

## Applied (2026-12-09 to 2026-12-14)

| ID | What changed | Replay / check | Re-measure |
|---|---|---|---|
| P1 | Global `~/.claude/hooks/destructive-guard.sh` now calls `destructive_guard.py`: same patterns; `rm -rf` of literal temp paths and data-only heredocs no longer ask. Backup: `destructive-guard.sh.bak-20261209`; tests: `~/.claude/hooks/tests/test_destructive_guard.py` (28 cases). The Codex hook is unchanged. | 3,552 recorded commands: 101 asked before, 46 now; 0 new prompts; the 55 removed were all temp cleanups or doc/PoC heredocs | M1, M3 |
| P2 | Plugin guard checks only heredoc bodies that run (`6037fe2`) | 3,549 recorded commands: 25 fewer prompts, 0 new | M4 |
| P3 | Her: agents may commit on feature branches (`approvals.agents_commit_feature_branches`, recorded in Her's `CLAUDE.md`; not committed in Her). gerson and ragy already pre-approved commit, push/PR and merge; agentsForStocks has no config | guard: commit allowed, push still asks | M1 |
| P4 | Playbook: no `sleep` polling; remote branches deleted only at merge (`a5281a0`) | — | M5 |
| P8 | security-reviewer: routed only on named trust-boundary triggers; `sonnet` by default, `opus` for auth/access/crypto/payments/baseline; diff-first reading; cheap re-reviews; eval `internal-change-skips-security` (`a7c569b`) | eval not run yet (billed) | security-reviewer runs and cost per plugin session; review verdict mix |

| P9 | team-lead "Lead economy": delegate investigation and hands-on work, batch checks, small output, one session per round (from P6's analysis: `docs/findings/2026-12-09-cost-and-lead.md`) | — | M6, M8, M9 |

| P10 | Planning: slice first, then widen. New playbook `references/planning.md` (slice / widen / foundation / hardening, when to go vertical or horizontal, milestone card); PM, architect, `project-adopt` and team-lead follow it; a sprint serves one milestone | Friction log 2026-12-10 (planning) | Eval `roadmap-slices` (not run yet, billed); next roadmap the PM writes: every milestone has a card, M1 is a walking skeleton, no unexplained horizontal bucket |
| P11 | Stage summary: fixed 7-part message to the user at every gate, sprint end, milestone close and round end (`references/status-template.md`) | Friction log 2026-12-10 (summaries) | User feedback on the next summaries; friction rows in area `summaries` stop |
| P12 | Her and jobOps: push, PR and squash-merge after green CI and reviews pre-approved (2026-12-12, user decision); production steps still ask | 60 of 125 prompts in two days | M1 plugin prompts per session |
| P13 | team-lead cache rules: fresh session after an hour idle or at round end; Paseo heartbeat keep-alive (every 30 min, max 6) while waiting mid-round; none per small task (plugin 1.5.0) | `docs/findings/2026-12-12-two-day-analysis.md` | M12 |
| P14 | QA: first line `VERDICT: APPROVED` / `VERDICT: CHANGES REQUESTED` (plugin 1.5.0) | 26 of 40 QA verdicts unreadable | verdict coverage in report section 5 |
| P15 | Planning briefs scoped to the next milestone (plugin 1.5.0) | planning runs $2.50–6, one $20 | cost per planning run |
| P16 | team-lead: implementation briefs carry likely files, exact verification commands and the acceptance check; read-only lookups go to `Explore` on haiku (plugin 1.5.0) | backend median 55 tool calls, 5 failed; Explore on opus $0.57 a run | backend tool calls and failures per run; lookup cost |
| P17 | Effort per agent: `high` for architect and PM, `medium` for the rest; per-call `high` for high-risk reviews and risky implementation, `low` for re-reviews and lookups; planning hybrid (one full pass, then a delta per milestone); up to 4 developer agents at once (plugin 1.5.0) | effort was `medium` for every run; planning 22% of cost; 14.6% rework | effort column in report section 5, M13, M14, Q1–Q4 |
| T11 | Done: effort per run, M13 planning, M14 parallelism, Q1 first-pass approval, `--github` quality (Q2 reverts, Q3 rework, Q4 CI on the default branch) | quality was measured only before merge |
| P18 | team-lead (plugin 1.6.0): one batched state check per round; CI waited for with one background `gh pr checks --watch` per PR (auto-merge is unsafe without required checks, which private free-plan repos cannot have); release verification delegated to devops-engineer; keep-alive by default whenever the lead waits mid-round | `docs/findings/2026-12-14-lead-review.md`: 46 CI polling calls, ~40 production checks, ~87 file reads by the lead, heartbeat used once in 10 sessions | lead Bash calls per session, M8, M12 |
| P19 | `scout` agent: read-only lookups on Haiku at low effort without CLAUDE.md; the lead's cheap-lookup rule points to it (plugin 1.7.0) | 2 of 3 Explore runs used Opus ($0.58) despite the Haiku rule; ~87 file reads by the lead | scout runs and cost (report section 5); lead investigate/read share (section 4) |
| P20 | Plugin guard (plugin 1.8.0): commit and push checks follow `cd`, `git -C` and literal variables into worktrees; text rules see through `git -c/-C` options; a push is denied when any unpushed commit holds a likely secret; opt-in `guard.protect_main_checkout` | jobOps: 21 of 183 recorded commits ran in another folder than the one scanned, 40 pushes used `git -c/-C` and skipped the push rules; lessons of 2026-12-11, 12-12 and 12-14. Replay of 11,801 recorded commands: 0 prompts lost, 6 new, all real push, branch-delete or reset commands | M1; secrets caught in CI (should be 0); new rows in jobOps `docs/LESSONS.md` |
| P7 | Done 2026-12-15: 12 of 12 rejected security reviews were justified and both high findings already had a PoC, so no proof requirement was added | `docs/findings/2026-12-15-security-review-precision.md` | — |
| P20 | P5 applied: agents other than devops never run production commands; "Needs production" in the handoff (plugin 1.9.0) | 26 agent production prompts, 402 min waiting (2026-12-14 to 20) | agent hook asks per session |
| P21 | B1 release convention (`commands.release`, `commands.release_verify`), B2 parallel-stream rule (plugin 1.9.0); B3 status line (user setting) | 22 release prompts, ~40 release checks by the lead | release prompts per release |
| P22 | Prompt audit (plugin 1.9.1): `rules-gate` runs once per PR, by QA, and the lead reads its result; the security-reviewer returns its handoff block and the lead appends it; model and effort lines now name scout, designer and devops | The lead and QA were both told to run the same gate (corrected 2026-12-22: QA never ran it, 0 of 114 runs; see P23); the playbook told a read-only agent to write `docs/STATUS.md`; the effort line said `medium` for scout, which is `low` | M9, Q1, Q3 |
| P23 | Self-contained agents (plugin 1.10.0): the build loop, the review-readiness step and the QA Definition of Done table are in the playbook instead of pointers to installed skills; work item card (goal, acceptance, failure case, out of scope, verify by) for every tracker; authors merge the integration branch before QA; `docs/FRICTION.md` is created at setup and filled at round end; `[team]` lessons are collected across projects | `docs/findings/2026-12-22-skill-use.md`: 0 of 230 QA, developer and devops runs loaded a skill; 3 of 11 readable QA rejections were conflicts or merge order; 0 of 5 projects had a friction log | Q1, Q3, M7; QA rejections caused by conflicts; share of QA reports with the table; cost per QA run |
| P24 | Four rules from an outside skill (`orchestrate`, posted on X by Yahav Fuchs), plugin 1.11.0: (1) failed work is diagnosed first, then gets one run on `opus` before the user is asked; (2) QA reports every finding with a confidence and lists unconfirmed ones separately; (3) built-in agents always get an explicit `model`; (4) briefs state the full scope. Not taken: unlimited parallelism, a final Opus review of the whole job, its price table (out of date) | (1) the lead went to the user after 2 rounds on the same model; no measurement of how often; (2) 95% first-pass approval against 18% rework (`docs/findings/2026-12-14-lead-review.md`), a suspicion; (3) 2 of 3 Explore runs used Opus; (4) no measurement. The post has no measurements either. Text changes only: no eval was run | checkpoint item 11; Q1, Q3, M7 |
| P25 | See the change work, and clean up after it (plugin 1.12.0, merged together with P24): `project-setup` offers a project `verify` skill, which the build loop and QA follow; the permission mode check recommends `auto` and explains `autoMode` with `"$defaults"`; CI that never started goes to the user once instead of counting as red; the lead removes merged worktrees at round end | Setup review 2026-12-24 over 5 projects: no project had a `verify` skill; about 35% of recorded permission modes in 21 days were `bypassPermissions`; one `autoMode` list without `"$defaults"` had replaced the built-in environment; CI was blocked by billing in 4 repositories; 42 merged worktrees were left in 3 projects. `git worktree remove` was checked in a scratch repository: it deletes ignored files without a warning. Text changes only: no eval was run | Q3, Q4 `ci_runs_not_started`; share of handoffs that say what was observed; merged worktrees left per project; sessions in `bypassPermissions` |
| P26 | The user's own guard no longer asks for `rm -rf` of a variable that the same command set to a `mktemp` result or a literal temp path (user config, not this repo; backup `destructive_guard.py.bak-20261225`); playbook rule 10 shows the form | Replay of about 11,340 recorded commands: 115 prompts before, 65 after, 0 new; every freed command was read | checkpoint item 13; M1, M3 |
| P27 | Live log and stored handoffs (plugin 1.13.0): hooks record agent start and end and the exact wait of each prompt; a team agent without a complete `handoff` block is sent back once; full reports are kept per item outside the repo; a notification on this computer after 5 and 30 minutes; `tools/insights/live.py` shows who works, waits or went quiet. Closes T5 | 1 of 185 developer and review runs wrote its handoff to `docs/STATUS.md`; waits were known only after the fact and included run time | share of complete handoffs; exact waits |
| P28 | `/team-health` (plugin 1.13.0): the last days against the 14 before, with thresholds, the likely cause of a rise, items that don't pass, and the approvals the data allows to open; a reminder at session start after 3 days; `references/trust.md` holds the measurement plan and what closes an approval again | User request 2026-12-25; 424 prompts in 18 days, none rejected | findings that led to a change |
| P29 | Speed and release proof (plugin 1.13.0): focused tests while working and the full suite once; independent calls in one turn; steps under 4 minutes; a release is finished only with the output of `release_verify` from the released copy | `docs/findings/2026-12-25-tracking-and-approvals.md`: median 7 test runs per backend run; 172 of 174 large context rewrites followed a step of about 5 minutes or more | context rewrites, cost and active minutes per backend run |
| P30 | Measurement fix (plugin 1.13.1): verdicts and rounds are read from `SubagentHandback`; every round of a resumed agent counts; `health.py` compares cost and time per round; the live log pauses only for an agent's own background task and never drops a complete handoff | From 2026-12-25 on, 0 review verdicts were recognized, and a finished handoff was logged as `agent_pause` and not stored: `background_tasks` lists the whole session, including the stopping agent (recorded with Claude Code 2.1.355). Q1 with every round: 65% of 117 items (2026-12-09 to 24), 31% of 13 items (2026-12-25 to 27) | share of review runs with a verdict; stored handoffs per agent run |
| P31 | Quality control (plugin 1.14.0): a rejected review names its causes with fixed codes (`references/review-causes.md`, checked by the live log hook); `health.py` reports repeated causes, items merged without an approving review and, with `--github`, merges with CI that was red or never started and later repairs; Q1 needs a first-round approval from every reviewer | 31 rejections read on 2026-12-26: normalization bypasses, stale documents and unrealistic test data came back again and again. 2026-12-20 to 27: 19 of 19 merged jobOps PRs had CI that never started; 10 items had no approving review in the transcripts. Q1 by the new rule: 29% of 38 items, 58% of 93 in the 14 days before | share of rejections with causes; merges without approval; the top cause after a change that targets it |
| P32 | Daily report (plugin 1.15.0): `tools/insights/daily.py` writes one page in Hebrew every morning without a model, from a macOS LaunchAgent that the user installs; cost per day includes the lead | User request 2026-12-26: a daily and a weekly view of quality, cost, communication and control. Real data for 2026-12-26: 27 runs, $79 of which the lead $35 | whether the user reads it, and findings that led to a change |
| P33 | Weekly report (plugin 1.16.0): `tools/insights/weekly.py` compares 7 full days with the 7 before and marks a change only above the noise; the user-invoked skill `team-weekly` reads the rejected reviews and proposes up to three improvements; each approved one is followed by a metric with a stored baseline | User request 2026-12-26, and improvements P1–P32 whose effect was checked by hand or not at all. Real data for 2026-12-20 to 12-26: first review passed 37% of 38 items (60% of 25 before), $7.05 per merged item ($5.20) | share of followed improvements that end as `helped`; whether the user runs it weekly |
| P34 | Developer self-check before the handoff (plugin 1.17.0): each new behavior is broken once to see its test fail, and documents are searched for statements the change made false; the results are the required handoff fields `proof` and `docs`, checked by the live log hook | First weekly review (30 rejected reviews, 2026-12-22 to 26): tests that can't fail or miss an important behavior blocked 5 items in 2 projects, and only QA was told to check that; missing document updates in 4 items of 1 project, although the Definition of Done asks for them | followed as improvement 1: `first-pass`; also minutes per developer run, and handoffs returned |
| T12 | Q4 counts CI runs that never started separately (`Q4_ci_runs_not_started`) | 10 of 11 jobOps failures were billing refusals | — |
| C1 | 2026-12-22: Claude Opus 5.6 and Sonnet 5.6 (released 2026-12-21). The agents use the `opus` / `sonnet` aliases, so no agent file changed; the CLI was updated 2.1.331 → 2.1.355, where `opus` resolves to `claude-opus-5-6` and `sonnet` to `claude-sonnet-5-6` (checked with one request each; 2.1.331 rejected both IDs as `unrecognized_model`) | model release | Confounds E1, E2 and the next checkpoint: compare only sessions on the same model generation (filter by model in `agents.csv` / `--lead-model`) |
| T9 | Friction log: the team-lead records the user's complaints in each project's `docs/FRICTION.md`; rolled up in `docs/FRICTION_LOG.md` at each checkpoint | User request 2026-12-10 | Collected at every checkpoint |

Re-measure after a week of real use: `python3 -I tools/insights/insights.py ... --since 2026-12-10`, then compare with the baseline and record the result in `docs/findings/`.

## Candidate changes (ranked by evidence)

| ID | Change | Evidence | Where | Risk / trade-off | Verification |
|---|---|---|---|---|---|
| P1 | Global destructive-guard: allow `rm -r` when every target is under `/tmp`, `/private/tmp` or `$TMPDIR`; ignore heredoc bodies | A2, A3: 64 of 90 global prompts (all sessions) | `~/.claude/hooks/destructive-guard.sh` (user config, not this repo) | Low; a crafted temp path could still point elsewhere (symlink), so resolve paths first | Replay the 90 recorded commands: expected prompts drop, real destructive ones still ask |
| P2 | Plugin guard: apply `bash_rules` to the command with inert heredoc bodies removed (as `is_commit` already does) | A4: about 10 of 41 | `hooks/scripts/guard.py` | A Python heredoc that runs `git push` via subprocess would no longer ask; decide whether interpreters (`python`, `node`) count as "runs it" | New red tests in `hooks/tests/test_hooks.py` from the recorded cases; replay the 41 |
| P3 | Approval policy for routine Git operations that were always approved (delete merged feature branch, open PR, commit on feature branch) | A5 | `project-setup` questions + `approvals.*` in config | Policy choice, not a bug; the user decides per project | Count prompts per session after the change |
| P4 | Playbook: no `sleep` polling; use `gh pr checks --watch` in a background command or a monitor | B2 | `skills/team-playbook` (agent rules) | Low | M5 goes to 0 |
| P5 | Background agents avoid prompt-triggering steps (push, branch delete, temp cleanup) and hand them back to the lead | A6 | agents + playbook | Medium; changes the workflow | Agent prompts and waiting notices drop |
| P6 | Done: lead cost analysis (`docs/findings/2026-12-09-cost-and-lead.md`), led to P9 | D2–D4 | analysis only | None | — |

## Tracking improvements

| ID | Improvement | Why |
|---|---|---|
| T1 | Done: `cost-state` is a snapshot (missing or stale); the tool estimates the rest from tokens at fitted prices | — |
| T2 | In the tool, flag plugin-guard prompts that match only inside heredoc/quoted text (re-run the guard's rules) | measures M4 automatically |
| T3 | Done as T11 (`--github`): reverts, fix PRs on the same code files, CI failing on the default branch | — |
| T4 | Done: plugin version per session from the plugin's git history at the session start | — |
| T6 | Done: lead efficiency per session (requests, context, call mix) | M8, M9 |
| T7 | Done: work items (agent runs per issue/PR, merged, cost, hours to merge) | M10 |
| T8 | Done: security routing compliance (trigger named, model) | M11 |
| T10 | Done 2026-12-12: lead cache rewrites per session (report 4b) and M12 (rewrite cost share of the lead, rewrites per session); QA verdicts in any common wording are normalized | 39% of lead cost was cache rewrites; 26 of 40 QA verdicts were unreadable |
| E2 | **Started 2026-12-14 in jobOps** (`.claude/settings.local.json` `model: sonnet`, local; backup `/private/tmp/jobops-settings.local.json.bak-20261214`; in Paseo pick Sonnet when starting the session). Lead on Sonnet: run the lead with `/model sonnet` for at least 3 rounds in one project, then compare with `--lead-model sonnet` vs `--lead-model opus`: lead cost per merged item, review rounds, CHANGES REQUESTED share, reverts. Effort is already `medium` everywhere (`CLAUDE_EFFORT=medium` overrides agent `effort`), so effort is not a lever without changing that variable | Lead is 42% of cost; Sonnet is half the price per token |
| E1 | Agent model experiment: run the same kind of item (e.g. backend-developer) on `opus` for a few rounds and compare requests, output tokens, tool errors, review rounds and cost per merged item with `sonnet` | The Opus vs Sonnet estimate assumes equal tokens; no same-task data yet |
| T5 | Done as P27: a local event log via plugin hooks | native prompts are invisible today |

## Backlog (deferred by the user; B1–B3 done 2026-12-20)
| ID | Task | Evidence | Notes |
|---|---|---|---|
| B1 (2026-12-14) | Generic release convention: `commands.release` and `commands.release_verify` in the project config; devops-engineer writes both scripts once per project that releases; the lead runs a release as one command (one approval) and verifies with one command that returns a pass/fail table; `project-setup` asks for both fields | jobOps 2026-12-12 to 14: 22 production approval prompts on release steps, ~40 release checks by the lead | Content differs per project (jobOps: pull, `npm ci`, launchd restarts; Her: deploy to `agent-lab`; gerson: no release); only the convention is generic |
| B2 (2026-12-14) | Split work into parallel lead sessions per independent stream (3+ items each, no shared code files; one lead owns releases; per-stream section in `docs/STATUS.md`) | `docs/BACKLOG.md` changed in 12 of 37 jobOps PRs; each lead starts at 58k context | Discussed, not decided |
| B3 (2026-12-14) | Claude Code status line with context size and minutes since the last request, so the user knows when to open a fresh session | 21% of lead cost was cache rewrites after the user returned | User setting, not plugin |

## Decisions needed from the user
- GitHub Actions in jobOps is blocked by billing (payments failed or spending limit): fix it, or keep merging on local checks.
- E2: start jobOps sessions on Sonnet (pick Sonnet in Paseo) for at least 3 rounds, then decide.
- E1: after at least 5 merged items per arm in Her, decide whether implementation agents move to Opus.
- Medium security findings: keep CHANGES REQUESTED, or approve with a required follow-up (from P7).
- Evals for plugin 1.12.0 (P24, P25) were not run, because they are billed: approve a run (checkpoint item 8), or rely on the checkpoint measurements.
- Audit of the global Claude instructions (2026-12-24): apply or drop its two proposed edits. The report is `instruction-audit.md` in the main checkout. It is untracked on purpose: it covers private settings and this repository is public.
- Approvals (2026-12-25): push and PR in the two projects where they still ask have 7 prompts together, below the threshold of 20. Keep measuring, or open them by choice.
- Move large local backlogs to GitHub Issues: creates many issues, so it needs a decision per project.
- Phone alert for a waiting prompt: today the alert is on this computer only. A phone needs a new service or a Paseo plugin.
