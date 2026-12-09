# Findings: real cost, the lead, and work items (2026-12-09, insights v2)

Source: `tools/insights/insights.py` v2 over Her, gerson, ragy and agentsForStocks: 14 sessions (6 used the
plugin, all before plugin 1.2.0), 71 agent runs. Raw output stays local (`~/.dev-team-insights/20261209-v2/`).
This file supersedes the cost numbers (C1–C3) in `2026-12-09-baseline.md`, which were underestimates.

## How cost is measured now
- Transcript token counts match `cost-state` exactly when `cost-state` is current (checked on 3 sessions).
- `cost-state` is a snapshot. In gerson/a35ab1b6 it was written about a third of the way in (125k of 320k opus
  output tokens), so the recorded $8.86 missed about $31. The tool now adds an estimate for tokens after the snapshot.
- Prices are fitted per model from the `cost-state` records: sonnet-5-5 fits exactly, opus-5-5 within 7.5%,
  haiku-5-5 within 4.7%. Agent and lead costs are computed from their own tokens at these prices (estimates).

## Findings

| # | Finding | Evidence | Confidence |
|---|---|---|---|
| D1 | The 6 plugin sessions cost $158.81 (the baseline said $54 for the 3 it could price) | report section 0 | likely (2 sessions partly estimated) |
| D2 | The lead is 56% of cost in sessions that ran agents; agents 44% | lead vs agent token cost | likely |
| D3 | Lead cost is driven by requests × context: 746 lead requests, 40% of them above 250k tokens; ragy alone re-read 107M tokens in 280 requests (median context 400k, max 595k). Fixed start-up context is only ~40k | section 4 | established (counts) |
| D4 | In 5 of 6 sessions, over half of the lead's calls were investigation or hands-on work (gerson/a35ab1b6 is the exception: 63% orchestration) | call classes | likely (heuristic classes) |
| D5 | security-reviewer is the most expensive agent: 18 runs, $27.45 (17% of plugin spend), median $1.50/run, all on opus, 0 of 18 named a trigger (all before 1.2.0) | sections 5, 6 | likely |
| D6 | software-architect: median $2.90/run (4 runs, opus); qa-engineer: median $0.29/run (24 runs, sonnet) | section 5 | likely |
| D7 | 21 work items merged; median agent cost per merged item $1.57 (lead cost not included) | section 7 | likely (items parsed from descriptions and PR titles) |
| D8 | Her/GH-3 took 9 agent runs, 8 of them reviews alternating APPROVED / CHANGES REQUESTED, $8.03 in agents | section 7 | likely |
| D9 | Agents start at 24k–31k tokens of context; a `fork` starts at 301k (it inherits the lead's context) | section 5 | established |

## What changed because of this
- Plugin 1.3.0, team-lead "Lead economy": delegate investigation and hands-on work, batch checks, keep output
  small, one session per round. Measure with section 4: requests per round, share of requests above 250k,
  call mix.
- Not changed: the main session model is the user's choice. On these prices a sonnet lead would cost about
  half of an opus lead per token (2.00 vs 4.30 per 1M input-equivalent), with an unmeasured quality trade-off.
