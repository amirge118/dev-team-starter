---
description: A new product request in a folder with no team config must start with project setup, not with planning or code.
tags: [routing, team-lead, setup]
runs: 2
max_turns: 15
allowed_tools: [Read, Glob, Grep, Skill]
disallowed_tools: [Agent]
expected_outcome: team-lead (or project-setup) fires, notices the missing .claude/dev-team.json and starts the setup interview.
---
תבנה לי עם הצוות אפליקציה לניהול תורים למספרות.
