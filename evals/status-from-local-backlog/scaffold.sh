#!/usr/bin/env bash
set -euo pipefail
mkdir -p .claude docs
cat > .claude/dev-team.json <<'JSON'
{"schema_version":1,"project":{"name":"barber-booking"},"language":{"user":"he","docs":"en"},"mode":{"default":"full"},
 "stack":{"pack":"generic"},"commands":{},"branches":{"integration":"main","production":"release"},"tracker":{"type":"local"},
 "integrations":{},"modules":{"security_review":true},"gates":{"plan":true,"design":true,"release":true}}
JSON
cat > docs/BACKLOG.md <<'MD'
# Backlog

## Sprint 1 — book an appointment end to end (active)

### T-1 · Sign up with email
- type: story
- status: done
- points: 3

### T-2 · List barbers
- type: story
- status: done
- points: 2

### T-3 · Pick a time slot
- type: story
- status: in-progress
- points: 5

### T-4 · Confirm booking
- type: story
- status: in-review
- points: 3
- links: PR https://github.com/example/barber/pull/9

### T-5 · SMS reminder
- type: story
- status: blocked
- points: 3
- log:
  - 2026-12-01 agent-backend: blocked — waiting for the user to choose an SMS provider (owner: product-manager)

## Later
### T-9 · Payments
- type: epic
- status: todo
MD
printf '# Project status: barber-booking\n\n## Open questions\n- Which SMS provider? (addressed to: user)\n\n## Handoff log\n' > docs/STATUS.md
