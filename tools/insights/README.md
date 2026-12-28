# insights: measure how the team actually works

`insights.py` reads the Claude Code transcripts of projects that use this plugin and reports
approval prompts, blockers, time and cost. It is read-only towards the transcripts and uses
the Python standard library only.

```bash
python3 -I tools/insights/insights.py \
  --project ~/Dev/Her --project ~/Dev/gerson --project ~/Dev/ragy --project ~/Dev/CursorP/agentsForStocks \
  [--since 2026-12-09] [--out DIR] \
  [--started-since 2026-12-10] [--started-until 2026-12-09] [--lead-model sonnet] \
  [--baseline docs/findings/2026-12-09-baseline-metrics.json]
python3 -I -B tools/insights/test_insights.py   # tests on synthetic transcripts
```

Output goes to `~/.dev-team-insights/<timestamp>/` by default, **outside the repo on purpose**:
even redacted command heads describe private work. Do not commit run output; copy only
aggregated numbers into `docs/findings/`.

| File | Content |
|---|---|
| `report.md` | Read this first: summary, overview, approval prompts, blockers, lead efficiency, lead cache rewrites (4b), agents, security routing, work items, sessions (with plugin version), cost model, data gaps |
| `events.jsonl` | One row per friction event: hook ask/deny, rejection, built-in denial, harness block, agent waiting for permission, interrupt, question to the user |
| `sessions.csv` | One row per session: cost, active/API time, approvals by source, agent runs |
| `agents.csv` | One row per subagent run: type, model, tokens, estimated cost, verdict, item key |
| `metrics.json` | The improvement plan's metrics (M1–M12) for the selected sessions; pass an earlier one as `--baseline` to get a now / baseline / change table in report section 0b |

## How numbers are derived
- **Cost**: Claude Code's own `cost-state` record (API list-price equivalent; it includes subagents). It is a
  snapshot: when the transcripts hold more tokens than it counted, or it is missing, the rest is estimated.
  Lead and agent costs are their own tokens at prices fitted per model to the `cost-state` records
  (section 9 of the report shows the fit error).
- **Lead efficiency**: context per request (input + cache read + cache write), requests above 250k, and a
  heuristic call mix (orchestrate / investigate / hands-on).
- **Work items**: agent runs grouped by tracker key or PR number (a PR maps to the key in its title);
  merged = a successful `gh pr merge` in the transcripts.
- **Rounds**: a resumed agent reports several times in one run. A round is a delivered `SubagentHandback` call (auto mode;
  a call that a hook blocked does not count) or, for agents that report as text, a finished turn that the lead answered.
  Verdicts are read per round, `review rounds` and M7 count rounds, and `health.py` compares cost and minutes per round.
  `docs/findings/2026-12-09-baseline-metrics.json` was made before this and counts runs, so its M7 and Q1 are not comparable.
- **Plugin version**: the plugin repo's commit at the session start (`--plugin-repo`, default this repo).
- **Active time**: gaps over 5 minutes between records count as idle.
- **Approval wait**: from the tool call to its result, for calls a hook asked about. Includes run time,
  so it is an upper bound on waiting.
- **Approval source**: `[dev-team-starter]` reasons come from this plugin's guard; `Destructive command`
  comes from the user's global `~/.claude/hooks/destructive-guard.sh`.

## Every few days: `health.py`
```bash
python3 -I tools/insights/health.py [--days 4] [--github] [--project ~/Dev/x]
python3 -I -B tools/insights/test_health.py    # its tests, and those of live.py
```
Finds every project with a team config by itself, compares the last days with the 14 days before them, and lists only what crossed a threshold (constants at the top of the file). Rises are compared inside one project. The `team-health` skill runs it and explains the result.

Its section "Quality control" holds:
- **First review**: an item passes only when every reviewer approved in their first round. Before plugin 1.14.0 only the first verdict counted, so a yes from security could hide a no from QA.
- **Merged without an approving review**: items a frontend or backend agent built whose last QA or security verdict before the merge was not an approval, or that had no QA review. PR numbers map to items through the merge commit, and items merged in one PR share its reviews. Reviews outside the transcripts are not visible, so check each one. Checked by hand on 2026-12-27: 10 flagged, 9 confirmed, 1 unclear (a verdict line that rejected one item and approved another in prose).
- **Causes of rejection**: the handoff field `causes` (`skills/team-playbook/references/review-causes.md`), from the live log, since plugin 1.14.0.
- With `--github`: the CI state of each merged PR (green, red, never started, missing) and `fix` PRs that touch the code files of a PR merged in the 7 days before.

## Every morning: `daily.py`
```bash
python3 -I tools/insights/daily.py [--day 2026-12-26] [--gh-user NAME]
python3 -I tools/insights/daily.py --install 08:00 [--gh-user NAME]     # macOS LaunchAgent; --uninstall removes it
python3 -I -B tools/insights/test_daily.py
```
A one-page report in Hebrew on yesterday: what needs attention, what went well, quality, cost with the lead included, handoffs and waits, merges. It uses no model. Reports are in `~/.dev-team-insights/daily/`, and `latest.html` is the newest. Days missed since the last report are filled in, up to 7. It holds the facts of one day; trends are in `health.py`.
- Cost counts the requests made on that day, at list price. "Usual" is the median run of the same agent type in the 14 days before, and a resumed run can hold several rounds.
- An item appears on the day of its last `gh pr merge`, so an item with several PRs appears once.
- The job runs from this checkout: on a branch without `daily.py` it fails, and `run.log` says so.

## Every week: `weekly.py`
```bash
python3 -I tools/insights/weekly.py [--end 2026-12-26] [--gh-user NAME]     # about 40 seconds
python3 -I tools/insights/weekly.py --improve "TITLE" --metric first-pass [--project NAME]
python3 -I tools/insights/weekly.py --close 3 --outcome helped
python3 -I -B tools/insights/test_weekly.py
```
The last 7 full days against the 7 before, as a Hebrew page in `~/.dev-team-insights/weekly/` and as text for the `team-weekly` skill, which also reads `<last day>-rejections.md`. The script uses no model; the skill does.
- **A change counts** only with 10 cases or more in both weeks. A share must differ by more than noise explains (z ≥ 1.64, so about 1 in 10 equal metrics still shows a change), an average by 20%.
- **`cause:<code>`** is the share of rejections that name this cause, among those that name any. It says nothing about how many rejections there were; `first-pass` and `review-rounds` do.
- **Improvements** live in `~/.dev-team-insights/improvements.json`. The baseline is the 14 days before the start and is stored, because Claude Code deletes transcripts after 30 days. The start day itself is not counted, and the later value covers at most the last 28 days. The result shows a correlation: the size of the work and the model change too.
- `--gh-user` defaults to the account the daily job was installed with.

## Right now: `live.py`
`python3 -I tools/insights/live.py [--project ~/Dev/x [--item T-12]]` shows open approval prompts, running and quiet agents, and the last handoffs. It reads the log of `hooks/scripts/team_log.py`, which starts with the first session after plugin 1.13.0.

## Merged items
An item counts as merged after a successful `gh pr merge` in the transcripts, or when a commit on the integration branch (or a local `<name>/integration` branch) names it. Before plugin 1.13.0 only the first counted, so older per-item costs of projects that merge locally are too high.

## Known gaps
- Native permission prompts that were approved leave no record.
- Sessions without a `cost-state` record show cost as n/a.
- Quality outcomes (defects, reverts) are not in transcripts; see `docs/IMPROVEMENT_PLAN.md` T3.

## Quality after merge (`--github`)
`--github` adds Q2 (reverted PRs), Q3 (PRs followed within 7 days by a `fix` PR touching the same files) and Q4 (failing CI runs on the default branch) from read-only `gh` calls in each project directory. It uses `gh`'s active account, or `GH_TOKEN` when set (for repositories only another account can read). Projects whose repository cannot be read are listed in `Q_github_skipped`.
