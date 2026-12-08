#!/usr/bin/env bash
set -euo pipefail
mkdir -p .claude docs src/components
cat > .claude/dev-team.json <<'JSON'
{"schema_version":1,"project":{"name":"barber-booking","summary":"Booking app"},"language":{"user":"en","docs":"en"},
 "mode":{"default":"full"},"stack":{"pack":"generic","package_manager":"npm"},
 "commands":{"install":"npm ci","lint":"npm run lint","typecheck":"","test":"npm test","e2e":"","build":"npm run build"},
 "branches":{"integration":"main","production":"release"},"tracker":{"type":"local"},
 "integrations":{"figma":{"enabled":false},"vercel":{"enabled":false},"supabase":{"enabled":false},"github_mcp":{"enabled":false}},
 "modules":{"design_intelligence":false,"anti_generic_audit":true,"security_review":true},
 "gates":{"plan":true,"design":true,"release":true},"guard":{"extra_ask_patterns":[]}}
JSON
printf '# Backlog\n\n## Sprint 2 — booking polish (active)\n\n### T-7 · Show available slots\n- type: story\n- status: done\n\n## Later\n' > docs/BACKLOG.md
printf '# Project status: barber-booking\n\n## Handoff log\n' > docs/STATUS.md
printf 'export function SubmitButton() {\n  return <button type="submit">Sumbit</button>;\n}\n' > src/components/SubmitButton.tsx
git init -q && git add -A && git -c user.email=e@e.invalid -c user.name=e commit -qm init
