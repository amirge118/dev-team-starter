# Trust: when an approval becomes automatic

An approval is worth its wait only when the answer is sometimes no, or when a wrong yes can't be undone. This page is the measurement plan: decided in advance, so that a change rests on numbers and not on a feeling. `tools/insights/health.py` does the counting, and the user makes every change.

## What can move

| Class | Reversible | Can it be opened? |
|---|---|---|
| Delete of a temp directory made in the same command | yes | open in the user's own guard since 2026-12-25 |
| Commit on a feature branch | yes | `approvals.agents_commit_feature_branches` |
| Push a feature branch, open a PR | yes | `approvals.agents_push_and_open_prs` |
| Merge to the integration branch, when it does not deploy | yes, with a revert | `approvals.lead_merges_to_integration`, with green CI and the reviews |
| Read-only command on production | yes | narrow the environment's `access_patterns` to an exact list of reads |
| Release, production data, force push, push to a protected branch, secrets, deleting anything not temporary | no | never; a high approval rate changes nothing here |

## The plan for one class
1. **Question:** does this prompt stop anything?
2. **Measure:** the prompts asked in the last 18 days and how many the user rejected. With no rejection in `n` prompts, the real rejection rate is below `3/n` (95% confidence): 20 prompts prove only "under 15%", 100 prove "under 3%". That is why the count matters only for actions that can be undone.
3. **Replay** (for a guard pattern): run the new rule over the recorded commands. Accept it when it frees only the intended commands and adds no prompt; read every freed command.
4. **Threshold:** at least 20 prompts, no rejection, reversible. Below that, keep measuring.
5. **Decision:** show the user the count, the hours waited and what could go wrong, for one project. Change the config only after an explicit yes, and record it with its date in the project's `CLAUDE.md` and `docs/STATUS.md`.
6. **Check again** at the next health run.

## What closes it again
Set the approval back to `false`, tell the user, and add a line to `docs/LESSONS.md` when one of these happens:
- a merge was reverted, or a `fix` had to follow within a day because of a merge without a question;
- an agent pushed something that had to be removed from the remote;
- an automatic delete removed something that was needed.

It opens again only through the plan above, counted from the day it closed.
