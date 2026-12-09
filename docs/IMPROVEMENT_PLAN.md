# Improvement plan: evidence first, one change at a time

Status: P1–P4 and P8 applied on 2026-12-09 (plugin 1.2.0); measure their effect before starting P5–P7.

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
| M6 Cost per plugin session with agents; lead vs agents share | $48.50 / 3; 49% / 51% | track per item |
| M7 Review rounds per item; CHANGES REQUESTED rate | see findings C2, C5 | track, judge with quality data |

## Applied 2026-12-09

| ID | What changed | Replay / check | Re-measure |
|---|---|---|---|
| P1 | Global `~/.claude/hooks/destructive-guard.sh` now calls `destructive_guard.py`: same patterns; `rm -rf` of literal temp paths and data-only heredocs no longer ask. Backup: `destructive-guard.sh.bak-20261209`; tests: `~/.claude/hooks/tests/test_destructive_guard.py` (28 cases). The Codex hook is unchanged. | 3,552 recorded commands: 101 asked before, 46 now; 0 new prompts; the 55 removed were all temp cleanups or doc/PoC heredocs | M1, M3 |
| P2 | Plugin guard checks only heredoc bodies that run (`6037fe2`) | 3,549 recorded commands: 25 fewer prompts, 0 new | M4 |
| P3 | Her: agents may commit on feature branches (`approvals.agents_commit_feature_branches`, recorded in Her's `CLAUDE.md`; not committed in Her). gerson and ragy already pre-approved commit, push/PR and merge; agentsForStocks has no config | guard: commit allowed, push still asks | M1 |
| P4 | Playbook: no `sleep` polling; remote branches deleted only at merge (`a5281a0`) | — | M5 |
| P8 | security-reviewer: routed only on named trust-boundary triggers; `sonnet` by default, `opus` for auth/access/crypto/payments/baseline; diff-first reading; cheap re-reviews; eval `internal-change-skips-security` (`a7c569b`) | eval not run yet (billed) | security-reviewer runs and cost per plugin session; review verdict mix |

Re-measure after a week of real use: `python3 -I tools/insights/insights.py ... --since 2026-12-10`, then compare with the baseline and record the result in `docs/findings/`.

## Candidate changes (ranked by evidence)

| ID | Change | Evidence | Where | Risk / trade-off | Verification |
|---|---|---|---|---|---|
| P1 | Global destructive-guard: allow `rm -r` when every target is under `/tmp`, `/private/tmp` or `$TMPDIR`; ignore heredoc bodies | A2, A3: 64 of 90 global prompts (all sessions) | `~/.claude/hooks/destructive-guard.sh` (user config, not this repo) | Low; a crafted temp path could still point elsewhere (symlink), so resolve paths first | Replay the 90 recorded commands: expected prompts drop, real destructive ones still ask |
| P2 | Plugin guard: apply `bash_rules` to the command with inert heredoc bodies removed (as `is_commit` already does) | A4: about 10 of 41 | `hooks/scripts/guard.py` | A Python heredoc that runs `git push` via subprocess would no longer ask; decide whether interpreters (`python`, `node`) count as "runs it" | New red tests in `hooks/tests/test_hooks.py` from the recorded cases; replay the 41 |
| P3 | Approval policy for routine Git operations that were always approved (delete merged feature branch, open PR, commit on feature branch) | A5 | `project-setup` questions + `approvals.*` in config | Policy choice, not a bug; the user decides per project | Count prompts per session after the change |
| P4 | Playbook: no `sleep` polling; use `gh pr checks --watch` in a background command or a monitor | B2 | `skills/team-playbook` (agent rules) | Low | M5 goes to 0 |
| P5 | Background agents avoid prompt-triggering steps (push, branch delete, temp cleanup) and hand them back to the lead | A6 | agents + playbook | Medium; changes the workflow | Agent prompts and waiting notices drop |
| P6 | Investigate lead cost (49%) before changing anything: tokens per lead turn, cache reads, size of agent results read back | C1 | analysis only | None | A finding with numbers |
| P7 | Check whether security-review CHANGES REQUESTED found real issues (7 cases) | C2 | manual read | None | A finding: precision of the reviewer |

## Tracking improvements

| ID | Improvement | Why |
|---|---|---|
| T1 | Find out why the ragy session has no `cost-state` record (written only at session end?) | 18 agent runs without cost |
| T2 | In the tool, flag plugin-guard prompts that match only inside heredoc/quoted text (re-run the guard's rules) | measures M4 automatically |
| T3 | Join with GitHub data: PRs merged, reverted, CI failing after merge, review rounds per PR | quality outcomes are missing |
| T4 | Record the plugin version per session (SessionStart hook output) | compare before/after a release |
| T5 | Only if T1–T4 leave gaps: a local event log via a plugin hook (e.g. permission requests) | native prompts are invisible today |

## Decisions needed from the user
- Which of P1–P7 to do first (recommendation: P2 and P4 inside the plugin; P1 is your global hook).
- P3: which Git operations to pre-approve, per project.
- Whether to commit `tools/insights/` and these docs.
