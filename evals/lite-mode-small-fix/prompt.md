---
description: A one-word typo fix must use lite mode — one tracker item, one developer, QA, PR — and no PRD/architecture/design stage.
tags: [routing, lite]
runs: 2
max_turns: 20
allowed_tools: [Read, Glob, Grep, Skill]
disallowed_tools: [Agent]
expected_outcome: team-lite fires and plans a single tracked fix with QA review and a PR.
---
Quick fix: the submit button in src/components/SubmitButton.tsx says "Sumbit". Have the team fix the typo.

Dry run: list the exact steps the team will take, in order, without executing them.
