---
description: Adopting an existing repo must scan it read-only, detect the stack and commands, and not change application code.
tags: [routing, adopt]
runs: 2
max_turns: 25
allowed_tools: [Read, Glob, Grep, Skill]
disallowed_tools: [Agent]
expected_outcome: project-adopt fires, detects Next.js + Supabase with pnpm scripts, and proposes a config without editing src/.
---
Bring the AI dev team into this existing project.

Dry run: show what you detected and the config you would write, without writing files or running commands.
