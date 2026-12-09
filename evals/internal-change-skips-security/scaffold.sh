#!/usr/bin/env bash
set -euo pipefail
mkdir -p .claude docs src/lib
cat > .claude/dev-team.json <<'JSON'
{"schema_version":1,"project":{"name":"barber-booking"},"language":{"user":"en","docs":"en"},"mode":{"default":"full"},
 "stack":{"pack":"nextjs-supabase","package_manager":"pnpm"},"commands":{"test":"pnpm test"},
 "branches":{"integration":"main","production":"release"},"tracker":{"type":"local"},
 "integrations":{"supabase":{"enabled":true,"staging_project_ref":"stg","production_project_ref":"prd"}},
 "modules":{"security_review":true},"gates":{"plan":true,"design":true,"release":true}}
JSON
printf '# Backlog\n\n## Sprint 3 (active)\n\n### T-22 · Rename formatSlot helper\n- type: chore\n- status: in-review\n- links: PR https://github.com/example/barber/pull/43\n' > docs/BACKLOG.md
printf '# Project status: barber-booking\n\n## Handoff log\n' > docs/STATUS.md
printf 'export function formatTimeSlot(d: Date): string {\n  return d.toISOString().slice(11, 16);\n}\n' > src/lib/time.ts
