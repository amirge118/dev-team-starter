# Checkpoint 2026-12-12: did the 2026-12-09 changes work?

A ready-to-run plan for the session that checks the data three days after the changes of 2026-12-09.
Owner: whoever runs it (Claude Code or Codex) with the user. Read this file, then
`docs/IMPROVEMENT_PLAN.md` and `docs/findings/2026-12-09-*.md`. Do not change plugin code before step 5.

## What changed (and what each change should move)

| ID | Change | Where / commit | Expected effect | Metrics |
|---|---|---|---|---|
| P1 | Global destructive guard: temp-dir `rm -rf` and data-only heredocs no longer ask | `~/.claude/hooks/destructive_guard.py` (not in git), 2026-12-09 | fewer global-guard prompts | M1 global, M3 |
| P2 | Plugin guard checks only heredoc bodies that run | `6037fe2` | fewer plugin-guard prompts on doc edits and PR bodies | M1 plugin |
| P3 | Her: agents may commit on feature branches | Her PR #21 | no commit prompts in Her | M1 plugin |
| P4 | Playbook: no `sleep` polling; delete branches only at merge | `a5281a0` | no harness blocks, fewer delete prompts | M5 |
| P8 | security-reviewer: named triggers only, sonnet by default, cheap re-reviews (1.2.0) | `a7c569b` | fewer and cheaper security runs | M11, M6 |
| P9 | team-lead "Lead economy": delegate, batch, small output, one session per round (1.3.0) | `e09283b` | smaller lead context, lower lead share | M6, M8, M9, M10 |
| — | Codex hook no longer blocks destructive commands | `~/.codex/hooks/rtk-rewrite.sh`, 2026-12-09 | not measurable (Codex is not in these transcripts) | — |

## Step 1: is the data valid?

1. **Window:** sessions that *started* on or after 2026-12-10. Sessions started on 2026-12-09 mix old and new
   versions and are excluded. A resumed old session (`--resume`) keeps its old start date and is excluded too.
2. **Version:** in report section 8 every session in the window shows plugin `1.3.0` or later. If not, find out
   why before using it.
3. **Sample size:** at least 3 plugin sessions, 2 of them with agents, and 5 merged items. If less, write
   "insufficient data", do not decide anything, and rerun the same command on 2026-12-16.
4. **Cost model:** report section 9 shows opus and sonnet fit errors at or below 10%. If higher, treat costs as
   unreliable and decide only on counts.
5. **Like with like:** the baseline (6 sessions) includes 3 setup/adoption sessions. Note the skills column
   (section 8) of the new sessions; if the mix is very different (e.g. only small fixes), say so next to every
   cost comparison.
6. **New projects:** `find ~/Dev -maxdepth 4 -path '*/.claude/dev-team.json' -not -path '*/node_modules/*'`.
   Add any new project to the command below.

## Step 2: run

```bash
cd ~/Dev/dev-team-starter
git log --oneline -1                                      # expect c0c716d or later
python3 -I -B tools/insights/test_insights.py            # 22 tests OK
python3 -I -B hooks/tests/test_hooks.py                  # 20 tests OK
python3 -I -B ~/.claude/hooks/tests/test_destructive_guard.py   # 3 tests OK
python3 -I tools/insights/insights.py \
  --project ~/Dev/Her --project ~/Dev/gerson --project ~/Dev/ragy --project ~/Dev/CursorP/agentsForStocks \
  --started-since 2026-12-10 \
  --baseline docs/findings/2026-12-09-baseline-metrics.json \
  --out ~/.dev-team-insights/checkpoint-20261212
```

Read `report.md` section **0b. Checkpoint metrics** first (now / baseline / change), then the sections named below.

## Step 3: what to check

Baseline values are from `docs/findings/2026-12-09-baseline-metrics.json` (6 plugin sessions, 23 merged items).

| Check | Metric (section 0b) | Baseline | Works if | If not, look at |
|---|---|---|---|---|
| P1 global guard | `M1_global_guard_prompts_per_session` | 9.17 | ≤ 3 | section 2 "By command category": no `rm -r of temp dirs` or `heredoc script` rows for global-destructive-guard |
| P2 + P3 plugin guard | `M1_plugin_guard_prompts_per_session` | 7.67 | ≤ 5 | section 2: plugin prompts should be push / PR / merge / production only; no commit prompts in Her |
| Prompts still needed? | `M2_prompts_approved_share` | 1.0 | — | if still ~1.0, list the categories that are always approved: candidates for the next narrowing |
| Long waits | `M3_prompts_over_10min_per_session` | 4.17 | ≤ 2 | section 2 median waits; section 3 agents waiting |
| P4 polling | `M5_harness_blocks_per_session` | 1.33 | 0 | section 3 "Rejected or blocked calls": which agent still sleep-polls |
| Agents stuck on prompts | `agents_waiting_permission_per_session` | 1.5 | < 1 | if not, start P5 (agents hand prompt-triggering steps to the lead) |
| P8 routing | `M11_security_trigger_named_share` | 0.0 | ≥ 0.9 | section 6: runs without a trigger |
| P8 model | `M11_security_opus_share` | 1.0 | ≤ 0.4, and only auth / access rules / crypto / payments / baseline | section 6: description of each opus run |
| P8 volume | `M11_security_runs_per_merged_item` | 0.78 | ≤ 0.5 | section 7: items with several security runs |
| P8 safety | manual | — | no merged PR that hit a trigger went without a security review | section 7: merged items without a security run; `gh pr view <n> --json files,title` for those that touch endpoints, auth, secrets, uploads, deps or CI |
| P9 context | `M8_lead_requests_over_250k_share` | 0.429 | ≤ 0.25 | section 4 per session: requests and context max |
| P9 context | `M8_lead_context_median` | 171774 | ≤ 120000 | section 4 |
| P9 turns | `M8_lead_requests_per_session` | 129.83 | down | section 4 |
| P9 delegation | `M9_lead_orchestrate_share` | 0.332 | ≥ 0.5 | section 4 call mix: which class dominates |
| P9 cost | `M6_lead_share` | 0.586 | ≤ 0.45 | section 4 lead cost vs session cost |
| Overall cost | `M10_all_in_cost_per_merged_item` | 7.18 | ≤ 5.0 (−30%) | sections 4, 5, 7 |
| Overall cost | `M10_agent_cost_per_merged_item_median` | 1.61 | ≤ 1.3 | section 5 by agent type |
| Quality guard | `M7_review_runs_per_merged_item` | 1.52 | not above 1.9 | section 7 items with many review rounds |
| Quality guard | `M7_changes_requested_share` | 0.32 | not above 0.40 | section 6 and 7 verdicts |
| Quality guard | `interrupts_per_session` | 0.33 | not up | section 3 |
| Quality guard | manual | — | no reverted merges | in each project: `git log --oneline --since 2026-12-10 -i --grep revert` |
| P9 fresh sessions | manual | — | the lead suggested a new session at round ends | `grep -l -i -e "fresh session" -e "new session" ~/.claude/projects/-Users-amirgefen-Dev-*/*.jsonl` (files from the window) |

## Step 4: decide (with the user)

| Result | Decision |
|---|---|
| Step 1 failed (too little data) | No decision. Rerun on 2026-12-16 with the same command. |
| P9 met its context and cost targets and the quality guard held | Start the sonnet-lead trial (step 5). |
| P9 missed: lead share still > 0.5 | From section 4, name the lead's most common investigation/hands-on calls and move that work to an agent in the team-lead skill; re-check at the next checkpoint. Do not start the sonnet trial yet. |
| P8 met, no trigger PR merged without review | Keep. |
| A trigger PR merged without security review | Tighten the routing list in team-lead (name the missed trigger); add an eval case for it. |
| P1/P2 met | Done. If a safe pattern still asks often, narrow it with red tests first. |
| Agents still wait for permission (≥ 1 per session) | Start P5. |
| Quality guard broke (more review rounds, more CHANGES REQUESTED, a revert) | Find which change caused it before any new change; consider reverting that change. |

## Step 5: sonnet-lead trial (only if step 4 says so)

- For the next 4–6 routine rounds (team-lite fixes and development rounds on defined issues), start a new
  session, run `/model sonnet`, then `/team-lead` (or `/team-lite`). Keep opus for planning, gates,
  setup/adoption, releases and incidents.
- Checkpoint 2, about a week later: run step 2 twice, with `--lead-model sonnet` and `--lead-model opus` (same
  `--started-since`), and compare section 0b.
- Make sonnet the default for routine rounds only if: `M10_all_in_cost_per_merged_item` is at least 30% lower,
  `M7_*` and `interrupts_per_session` are not worse by more than 25%, and there is no revert.

## Step 6: record

- Write `docs/findings/2026-12-12-checkpoint.md`: the section 0b table (aggregates only, no commands or
  transcript text), the step 1 validity notes, and the decisions.
- Update `docs/IMPROVEMENT_PLAN.md` (status, metric values, next steps).
- Commit by explicit paths; push only if the user asks.

## Until then (for the user)

- Work normally with the plugin; aim for at least 3 rounds with agents and 5 merged items in total.
- Start **new** sessions for the work (don't resume the sessions opened before 2026-12-09: Her `734573b7`,
  gerson `a35ab1b6`, ragy `8d4b6a40` run the old skills). One session per round.
- Keep the lead on opus during these days; the sonnet trial comes after the checkpoint.
- Avoid plugin changes during the window. If one is urgent, note its date here so it can be separated.

### Plugin changes inside the window
- 2026-12-10, plugin 1.4.0 (user request): P10 planning (slice first, then widen), P11 stage summary, T9 friction log. They change planning docs and the lead's summaries, not routing, models or hooks. Expected effect on the metrics: none on M1–M5 and M11; slightly more lead output at gates (M6, M8). Sessions in the window may show 1.3.0 or 1.4.0; both count.
- At the checkpoint, also collect open rows from each project's `docs/FRICTION.md` into `docs/FRICTION_LOG.md` (command in that file).

## Known limits

- Costs are partly estimates (`cost-state` snapshots, fitted prices). Counts are exact.
- Call classes and work items are heuristics (see `tools/insights/README.md`).
- Native permission prompts that were approved leave no record; Codex work is not measured.
