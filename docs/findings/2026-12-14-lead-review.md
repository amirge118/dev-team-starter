# Lead review (sessions started 2026-12-12 to 2026-12-14)

Source: `tools/insights/insights.py --started-since 2026-12-12 --github --baseline docs/findings/2026-12-09-baseline-metrics.json` over the five projects. 10 plugin sessions, all in jobOps (plugin 1.4.0 and 1.5.0), 59 agent runs, 16 merged items, 44 merged PRs on GitHub. Small sample from one project: directions, not settled values.

## Against the baseline
| Metric | Now | Baseline |
|---|---|---|
| Cost per plugin session | $7.59 | $27.54 |
| All-in cost per merged item | $4.74 (target ≤ $5: met) | $7.18 |
| Approval prompts per session | 3.9 | 16.8 |
| Lead requests per session; context median | 59; 115k | 130; 172k |
| Lead share of cost | 49% | 59% |
| Lead cache rewrites: share of lead cost | 21% | 39% (2026-12-10 to 12) |
| First-pass approval (Q1); CHANGES REQUESTED share | 95%; 3% | 67%; 27–32% |
| Rework within 7 days (Q3, corrected) | 18% | — |
| Reverts; failing CI on main | 0; 2.3% | — |

Q3 correction: the first version counted shared files (`docs/BACKLOG.md`, a shared e2e smoke test, `web/styles.css`) as rework and showed 54.5%; it now ignores docs, tests and files changed by 4+ PRs in the window. The 14.6% recorded on 2026-12-12 used the old rule.

## The lead now
- Lead is half the cost because agents got cheaper; its own cost per session fell from ~$16 to ~$3.8.
- Calls (10 sessions): 373 Bash, 59 Agent, 25 SendMessage. Bash by kind: reading files with grep/sed/cat ~87, python3 35, `gh pr checks` 31 + `gh run` 15 (CI polling), `git rev-parse` 27, production checks with curl/sqlite3/launchctl ~40, `gh pr merge` 21.
- Investigation/read is still about half of the lead's calls in every session, despite the "delegate investigation" rule.
- Keep-alive heartbeat used once in 10 sessions; 6 cache rewrites still came after the user returned (median idle 84–1,191 min).
- Lead start context is 58k (was 42–46k); agents start at 45k (was 36k). The team-lead skill grew only ~1k tokens, so most of the growth is elsewhere (not verified).
- Review verdicts: 95% first-pass approval and 3% CHANGES REQUESTED, against 18% rework after merge: reviews may now pass issues that a later fix catches. Worth a spot check before lowering any review cost.

## Candidate lead changes
1. CI waits: enable auto-merge after QA approves (`gh pr merge --auto --squash`, needs the repository setting) or one background `gh pr checks --watch` per PR, instead of polling.
2. Release verification (curl, sqlite3, launchctl) goes to devops-engineer with a short report.
3. Make the keep-alive the default whenever the lead ends a turn mid-round and waits for the user.
4. Reading state: one batched status command per round (open PRs, checks, branch tips) instead of many small reads.
5. E2 (lead on Sonnet): the lead's work is now mostly orchestration and shell checks, the profile where Sonnet is most likely to hold quality.
