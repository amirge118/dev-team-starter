# Two-day analysis (2026-12-10 to 2026-12-12): agents, sessions per round, cache cost

Source: `tools/insights/insights.py` over Her, gerson, ragy, agentsForStocks and jobOps with `--since 2026-12-10 --baseline docs/findings/2026-12-09-baseline-metrics.json` (22 sessions, 14 with the plugin, 108 agent runs), plus a per-request replay of the 13 plugin lead sessions on Opus. Aggregates only. Costs are estimates at the fitted list prices (Opus 4.00 / Sonnet 2.00 USD per 1M input-equivalent tokens; cache read 0.05×, 1h cache write 2×).

## Against the baseline
| Metric | Now | Baseline | Target | Result |
|---|---|---|---|---|
| Cost per plugin session | $17.48 | $27.54 | down | -37% |
| Lead share of cost | 42% | 59% | down | met |
| Lead requests > 250k context | 7% | 43% | ≤ 25% | met |
| Security reviews with a named trigger | 100% | 0% | ≥ 90% | met |
| Security reviews on Opus | 14% | 100% | ≤ 40% | met |
| Global-guard prompts per session | 0.57 | 9.17 | ≤ 3 | met |
| Plugin-guard prompts per session | 13.4 | 7.7 | ≤ 5 | **missed**: push/PR/merge in Her and jobOps (approvals off), jobOps production patterns before the 2026-12-10 fix |
| Agent cost per merged item (median) | $0.95 | $1.61 | down | -41% |
| All-in cost per merged item | $9.79 | $7.18 | ≤ $5.00 | **missed**: jobOps planning (T-56, T-57: $34.57 of PM, architect and designer runs) is not merged yet |
| CHANGES REQUESTED share | 27% | 32% | ≤ 40% | quality guard held |

## Sessions per round: what it saves
- Replay of the 13 lead sessions (cost $76 in the replay model): restarting whenever the context would pass 150k / 200k / 250k saves 10.8% / 7.5% / 5.9%. Most sessions already stay under 200k, so restarting more often now saves little. The big gain came from ending sessions per round: the one long 1.3.0 session (jobOps 3a489cdc, 184 requests, context up to 459k) cost $29.82 for the lead; the 1.4.0 sessions cost $3–10.
- Cache expiry costs more than context size. 35 lead requests came after more than about an hour idle (the prompt cache expires after 1 hour), and each re-wrote the whole context (median 127k tokens): about $43 of $110 lead cost (39%). Triggers: 19 after the user returned ($24.60), 12 after a tool result that waited over an hour (mostly unanswered approval prompts; $15.35), 4 after an agent finished ($3.35).
- Rule of thumb: continuing within the hour is cheap (re-reading 130k costs about $0.03 per request); after a break of an hour or more, a fresh session (about 50k to write, ~$0.40) is cheaper than resuming (~$1.00 to re-write 127k), provided `docs/STATUS.md` holds the next step. A new session per small task within the same hour gains nothing.

## Agents
- backend-developer: 24 runs, $37.42, median 55 tool calls, 5 failed, 24 active minutes; 22 production-environment prompts in jobOps (most before the 2026-12-10 pattern fix).
- qa-engineer: 40 runs, $15.46; the verdict is missing from 26 of 40 transcripts, so review-quality metrics see only a third of the reviews.
- security-reviewer: 21 runs, $8.36 (median $0.25 per run); every run named its trigger; Opus only for 3 high-risk reviews.
- Planning agents are the expensive runs: software-architect $29.43 in 5 runs (one jobOps T-57 run $20.31), ux-ui-designer $11.88 in 2 runs (median 87 active minutes), product-manager $13.64 in 3 runs.
- devops-engineer: 10 prompts in 5 runs (agent-lab production patterns in Her).

## Actions (applied 2026-12-12, plugin 1.5.0, user decision)
1. Approvals in Her and jobOps (push, PR, merge): pre-approved (P12).
2. Team-lead cache rules: fresh session after an hour idle or at round end; heartbeat keep-alive while waiting mid-round (P13).
3. QA handoff: require a machine-readable verdict line (`Verdict: APPROVED | CHANGES REQUESTED`) so quality metrics cover every review (P14); the tool also normalizes the common variants.
4. Planning cost: cap architect and designer runs (scope the brief per milestone, per `references/planning.md`) (P15).
5. Report section 4b and metric M12 track cache rewrites (T10).

## Added measures (same window, insights with `--github`)
| Measure | Value | Reading |
|---|---|---|
| Effort per run | `medium` for every developer, QA, security and devops run; planning runs mixed (`medium`, `high`, one `xhigh`) | the session default (`medium`) decided almost everything |
| M13 Planning share of total cost | 22% (10 runs) | the largest single lever after the lead |
| M14 Parallelism | median 4 agents at once; 75% of agent time in parallel | already parallel; waits on approvals and the lead are the bottleneck |
| Q1 First-pass approval | 67% of reviewed items | — |
| Q2 Reverts | 0 of 48 merged PRs | — |
| Q3 Rework within 7 days | 14.6% | the quality guard for cheaper settings |
| Q4 Failing CI on the default branch | 4.2% | — |

Planning per milestone vs once: a delta run re-reads its start context (~36k tokens, about $0.15–0.30 on Opus) plus the sections it changes; the measured planning cost is mostly long output and many tool calls (architect median 39 calls), which a narrower brief reduces. Decision: hybrid (P17); judge by M13 per milestone together with Q3.
