# Checkpoint 2026-12-20 (sessions started 2026-12-14 to 2026-12-20)

Source: `tools/insights/insights.py --started-since 2026-12-14 --github --baseline docs/findings/2026-12-09-baseline-metrics.json` over the five projects: 16 sessions (11 with the plugin, 10 of them jobOps, 1 gerson), 93 agent runs, 20 merged items, 48 merged PRs. Plugin 1.5.0 to 1.8.0.

| Metric | Now | Earlier | Baseline |
|---|---|---|---|
| Cost per plugin session | $11.02 | $7.59 (12-12 to 14) | $27.54 |
| All-in cost per merged item | $6.06 | $4.74 | $7.18 |
| Approval prompts per session | 6.4 | 3.9 | 16.8 |
| Lead share of cost | 52% | 49% | 59% |
| Lead requests above 250k context | 17% | 0% | 43% |
| Cache rewrites, share of lead cost (M12) | 23% | 21% | 39% (12-10 to 12) |
| Review runs per merged item; CHANGES REQUESTED | 1.8; 19% | 1.5; 3% | 1.5; 32% |
| First-pass approval (Q1) | 83% | 95% | 67% |
| Rework within 7 days (Q3) | 10% | 18% | — |
| Reverts (Q2); failing CI on main (Q4) | 0; 2.6% (+10 runs that never started) | 0; 2.3% | — |
| Planning share of cost (M13) | 3% (2 runs) | 2% | 22% |

## Findings
- **Q4 was wrong at first (22.9%).** 10 of 11 failing runs on jobOps `main` never started: GitHub Actions refused them ("recent account payments have failed or your spending limit needs to be increased"). The tool now counts such runs as `Q4_ci_runs_not_started`. jobOps merged 10 PRs on local checks, recorded as the user's decision in its `docs/STATUS.md` (2026-12-20). CI stays off until the billing is fixed.
- **One long session drove the cost up**: jobOps 2026-12-15, $48.42 for 11 merges, with lead context above 250k (17% of lead requests overall).
- **E2 barely ran**: 1 of 11 plugin sessions had a Sonnet lead, although jobOps `settings.local.json` sets `model: sonnet`; the sessions were started on Opus (likely the model picked in Paseo). Not enough data to decide; the trial continues.
- **Milestones (checkpoint item 1)**: 2 planning runs in the window; not enough new roadmaps to judge the card format. Carried to the next checkpoint.
- **Agents still hit production prompts**: 26 from backend, devops and QA agents, 402 minutes of waiting. Some were false matches in jobOps (`dedup.mjs --db /tmp/...` on a copy; `*.command` files named in `git mv`, `cat`, `grep`); replaying 10,518 recorded commands with narrowed patterns: 202 → 167 prompts, 0 new, every release step still asks.
- **P7 closed** by another session on 2026-12-15 (`docs/findings/2026-12-15-security-review-precision.md`): no false alarm in 12 rejections.

## Actions (2026-12-20, plugin 1.9.0, user request "do everything")
- P5: agents other than devops-engineer never run production commands; they work on copies and list "Needs production" steps for the lead.
- B1: `commands.release` and `commands.release_verify`; devops-engineer writes them; the lead releases in one command.
- B2: rule for a second lead session per independent stream.
- B3: status line `~/.claude/statusline.sh` (context size; cache warm minutes left, or cold with the tokens it would re-write). User setting, backup `/private/tmp/claude-settings.json.bak-20261220`.
- E1: started in Her (`CLAUDE.local.md`, not committed): implementation items alternate Opus and Sonnet.
- jobOps guard patterns narrowed (local config; backup `/private/tmp/jobops-dev-team.json.bak-20261220`).
