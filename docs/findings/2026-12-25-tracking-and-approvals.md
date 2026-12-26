# Tracking, approval waits and agent cost (2026-12-25)

Question from the user: speed up approvals, know when work is stuck or fails review, and see problems and rises every few days.

Data: recorded sessions from 2026-12-08, five projects with a team config. Waits in this file come from transcripts and are an upper bound: they include the run time of the command. The live log (P27) measures the wait alone.

## Approvals
- 424 hook prompts in 18 days, none rejected. The summed wait of the largest class, delete or reset, was 7,222 minutes; production was 1,483.
- 28 of the 58 recorded prompts of the user's own guard that could be read back were deletes of a temp directory held in a variable. They took 1,396 of 1,885 minutes of waiting.
- Replay of about 11,340 recorded commands with the new guard rule: 115 prompts before, 65 after, 0 new. All 32 distinct commands that no longer ask were read, and all of them delete temp targets.
- No rejection does not prove that a prompt is useless. With no rejection in n prompts the real rate is below 3/n (95%), so only reversible actions can move, and only after 20 prompts (`skills/team-playbook/references/trust.md`).

## Handoffs
- Agents wrote free-form reports; 1 of 185 developer and review runs wrote to `docs/STATUS.md`, although the playbook asked for it. So the full report reached only the lead.
- `commands.release` and `commands.release_verify` were set in none of the projects.

## Agent cost: the rise and its cause
The last 4 days against the 14 before: the median backend run cost $3.07 against $1.26, QA $0.60 against $0.31. The number of tool calls did not rise.

| Agent, Sonnet | runs | cost | tool calls | written to cache | large rewrites per run (mean) |
|---|---|---|---|---|---|
| backend 5.5 | 72 | $1.25 | 46 | 178k | 1 |
| backend 5.6 | 22 | $3.02 | 37.5 | 840k | 6 |
| QA 5.5 | 114 | $0.35 | 18 | 66k | under 1 |
| QA 5.6 | 38 | $0.62 | 17.5 | 148k | 1 |

Medians unless noted; cost and tool calls are for runs at `medium` effort (69, 22, 106 and 28 runs).

- An agent's prompt cache lives 5 minutes. 172 of the 174 large rewrites in runs on Sonnet 5.6 came after a step of about 5 minutes or more, 158 of them after a Bash command, mostly a full test suite or a wait for its log.
- In the backend runs, 85% of the tokens written to the cache were such rewrites.
- **Not separated:** the model changed on 2026-12-21 in the same days, and the project mix changed too. Output per tool call also rose (backend 701 to 1,245 tokens). So long steps explain the cache part; the rest may come from the model or from harder items.

## What was changed
P26 to P29 in `docs/IMPROVEMENT_PLAN.md` (plugin 1.13.0).

## Checked
- Unit tests of the hooks, the live log, the health check and the insights tool.
- With real Claude Code 2.1.355 in a scratch project: a QA report with a block was stored under its item; a report without one was sent back once and came back complete; an open prompt showed in `live.py`; the log recorded a wait of 8.1 s and a run time of 3.1 s separately (the test answered after 8 s, and the command slept 3 s).
- Not checked: the desktop notification after 5 real minutes, evals (billed), and whether the text rules change what agents do. The next checkpoint measures that.
