#!/usr/bin/env bash
set -euo pipefail
mkdir -p src/app supabase/migrations .github/workflows
cat > package.json <<'JSON'
{"name":"clinic-portal","private":true,"packageManager":"pnpm@9.12.0",
 "scripts":{"dev":"next dev","build":"next build","lint":"next lint","typecheck":"tsc --noEmit","test":"vitest run","test:e2e":"playwright test"},
 "dependencies":{"next":"15.0.0","react":"19.0.0","@supabase/ssr":"0.5.0","@supabase/supabase-js":"2.45.0"},
 "devDependencies":{"typescript":"5.6.0","vitest":"2.1.0","@playwright/test":"1.48.0"}}
JSON
touch pnpm-lock.yaml
printf 'export default function Page() { return <main>Clinic portal</main>; }\n' > src/app/page.tsx
printf 'create table appointments (id uuid primary key, patient_id uuid not null);\n' > supabase/migrations/20250101000000_init.sql
printf 'name: CI\non: [pull_request]\njobs:\n  ci:\n    runs-on: ubuntu-latest\n    steps:\n      - uses: actions/checkout@v4\n      - run: pnpm install && pnpm lint && pnpm test\n' > .github/workflows/ci.yml
printf 'NEXT_PUBLIC_SUPABASE_URL=\nNEXT_PUBLIC_SUPABASE_ANON_KEY=\n' > .env.example
git init -q -b main && git add -A && git -c user.email=e@e.invalid -c user.name=e commit -qm "feat: initial portal [CLN-1]"
