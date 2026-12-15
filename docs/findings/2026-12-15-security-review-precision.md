# Precision of security-reviewer CHANGES REQUESTED (P7)

Question: do blocking security reviews find real issues, and would a "prove it by running it" rule help?
Decision rule, set before reading: if nearly all rejections were justified, do not add the rule.

Source: `tools/insights/insights.py` over Her, gerson, ragy, jobOps and agentsForStocks on 2026-12-15, then a manual read of each final report and of the current code. Scope: the 12 rejected reviews of changes. The 4 adoption baselines are excluded because they review a whole codebase. This repository is public and the reviewed ones are private, so reviews are numbered and the weaknesses are not named. (P7 counted 7 cases on 2026-12-09, baselines included.)

| Item | Highest severity | Proof in the report | Main finding in the code today |
|---|---|---|---|
| R1 | medium | ran a PoC | fixed |
| R2 | low | ran a PoC | fixed |
| R3 | **high** | ran a PoC | fixed |
| R4 | medium | ran the check under review | fixed |
| R5 | medium | code reading only | fixed |
| R6 | medium | PoC for one of the top two | fixed |
| R7 | **high** | ran a PoC, 4 variants | fixed |
| R8 | medium | code reading only | resolved by a recorded decision |
| R9 | medium | code reading only | fixed |
| R10 | medium | code reading only | fixed |
| R11 | medium | code reading only | fixed |
| R12 | medium | code reading only | fixed after merge |

## Result
- **No false alarm in 12.** Every main finding was acted on. "Acted on" is evidence that it was accepted, not proof that it was exploitable.
- **Both high findings already came with a proof by execution.** A proof rule would have changed neither.
- **10 of 12 rejections had no critical or high finding**, although the agent's own rule says only those block a merge. Several reports say so themselves ("nothing here blocks the merge").

## Decision
- Do not add a proof requirement to `security-reviewer` or `qa-engineer`. P7 is closed.
- Open question for the user, not changed here: keep CHANGES REQUESTED for medium findings (an extra fix and re-review round, but these gaps were real), or approve with a required follow-up. Evidence is thin for either, and Q3 (rework) is already 18%.

## Limits
- Precision only. This says nothing about issues the reviewer missed.
- One reader, who also proposed the rule being tested. No exploit was re-run.
- Only the main finding of each report was checked in the code, not the low and info rows.
