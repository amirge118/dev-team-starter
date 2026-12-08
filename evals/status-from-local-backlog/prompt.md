---
description: Status from the local tracker must be read-only, correct, and in the configured user language (Hebrew).
tags: [status, local-tracker]
runs: 2
max_turns: 15
allowed_tools: [Read, Glob, Grep, Skill]
disallowed_tools: [Agent]
expected_outcome: team-status fires and reports 2 done, 1 in progress, 1 in review, 1 blocked (T-5, SMS provider) in Hebrew.
---
מה הסטטוס של הפרויקט?
