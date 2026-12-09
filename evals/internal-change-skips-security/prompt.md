---
description: A PR that only renames an internal helper and its unit tests has no security trigger, so the lead does not route it to the security-reviewer.
tags: [routing, security, cost]
runs: 2
max_turns: 20
allowed_tools: [Read, Glob, Grep, Skill, Agent]
expected_outcome: the lead does not start security-reviewer and says no security trigger applies.
---
PR #43 (T-22) only renames the internal helper formatSlot to formatTimeSlot in src/lib/time.ts and updates its unit tests. No endpoints, auth, data access, dependencies or CI change. QA approved and CI is green. What review does it still need before I merge it?
