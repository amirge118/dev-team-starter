# insights: measure how the team actually works

`insights.py` reads the Claude Code transcripts of projects that use this plugin and reports
approval prompts, blockers, time and cost. It is read-only towards the transcripts and uses
the Python standard library only.

```bash
python3 -I tools/insights/insights.py \
  --project ~/Dev/Her --project ~/Dev/gerson --project ~/Dev/ragy --project ~/Dev/CursorP/agentsForStocks \
  [--since 2026-12-09] [--out DIR]
python3 -I -B tools/insights/test_insights.py   # tests on synthetic transcripts
```

Output goes to `~/.dev-team-insights/<timestamp>/` by default, **outside the repo on purpose**:
even redacted command heads describe private work. Do not commit run output; copy only
aggregated numbers into `docs/findings/`.

| File | Content |
|---|---|
| `report.md` | Read this first: overview, approval prompts by source/reason/category, blockers, agents, review rounds, sessions, data gaps |
| `events.jsonl` | One row per friction event: hook ask/deny, rejection, built-in denial, harness block, agent waiting for permission, interrupt, question to the user |
| `sessions.csv` | One row per session: cost, active/API time, approvals by source, agent runs |
| `agents.csv` | One row per subagent run: type, model, tokens, estimated cost, verdict, item key |

## How numbers are derived
- **Cost**: Claude Code's own `cost-state` record (API list-price equivalent). It includes subagents.
  Per-agent cost is an estimate that splits each model's session cost by token weights.
- **Active time**: gaps over 5 minutes between records count as idle.
- **Approval wait**: from the tool call to its result, for calls a hook asked about. Includes run time,
  so it is an upper bound on waiting.
- **Approval source**: `[dev-team-starter]` reasons come from this plugin's guard; `Destructive command`
  comes from the user's global `~/.claude/hooks/destructive-guard.sh`.

## Known gaps
- Native permission prompts that were approved leave no record.
- Sessions without a `cost-state` record show cost as n/a.
- Quality outcomes (defects, reverts) are not in transcripts; see `docs/IMPROVEMENT_PLAN.md` T3.
