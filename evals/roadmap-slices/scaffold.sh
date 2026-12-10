#!/usr/bin/env bash
set -euo pipefail
mkdir -p .claude docs
cat > .claude/dev-team.json <<'JSON'
{"schema_version":1,"project":{"name":"barber-booking"},"language":{"user":"en","docs":"en"},"mode":{"default":"full"},
 "stack":{"pack":"generic"},"commands":{},"branches":{"integration":"main","production":"release"},"tracker":{"type":"local"},
 "integrations":{},"modules":{"security_review":true},"gates":{"plan":true,"design":true,"release":true}}
JSON
cat > docs/PRD.md <<'MD'
# PRD: barber-booking (approved)

## Problem
Customers of small barbershops book by phone; barbers lose time and miss calls.

## MVP (Must)
- Customer picks a barber, a service and a free time slot, and books it.
- Customer gets a confirmation screen and an email.
- Barber sees today's bookings and can cancel one.
- Email sign-in for customers and barbers.

## Should / Could
- SMS reminders, waiting list, payments with deposit, ratings, multiple shop locations.

## Non-functional
Mobile first, Hebrew and English (RTL), WCAG 2.2 AA.
MD
printf '# Project status: barber-booking\n\n## Handoff log\n' > docs/STATUS.md
