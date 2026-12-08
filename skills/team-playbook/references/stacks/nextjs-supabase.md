# Stack pack: Next.js + Supabase (+ Vercel)

Used when `stack.pack` is `nextjs-supabase`. It usually goes together with `integrations.supabase` and `integrations.vercel`. Templates: `templates/stacks/nextjs-supabase/` (CI workflows, PR template, labels, dependabot).

Suggested `commands` for the config (with pnpm): install `pnpm install --frozen-lockfile`, lint `pnpm lint`, typecheck `pnpm typecheck`, test `pnpm test`, e2e `pnpm test:e2e`, build `pnpm build`.

## Default stack
Deviate from it only with an ADR.
- Next.js (App Router), TypeScript in strict mode, Tailwind CSS and shadcn/ui.
- Supabase: Postgres, Auth, Storage, Realtime and Edge Functions.
- Vercel for hosting.
- Vitest, Testing Library, Playwright and @axe-core/playwright for tests.

## Scaffold
```bash
pnpm create next-app@latest <app> --ts --tailwind --eslint --app --src-dir --import-alias "@/*" --use-pnpm
pnpm dlx shadcn@latest init
pnpm add @supabase/supabase-js @supabase/ssr zod react-hook-form @hookform/resolvers
pnpm add -D vitest @vitejs/plugin-react @testing-library/react @testing-library/jest-dom jsdom @playwright/test @axe-core/playwright prettier prettier-plugin-tailwindcss supabase
pnpm exec supabase init
```
Check the current versions and APIs before you scaffold (Context7 or the official docs), because these tools change quickly.
Add these package.json scripts: `typecheck: tsc --noEmit`, `test: vitest run`, `test:e2e: playwright test`, `db:types: supabase gen types typescript --project-id $SUPABASE_PROJECT_ID > src/types/database.ts`.

## Structure
```
src/app/              routes; (marketing), (app) route groups; api/ route handlers
src/components/ui/    shadcn primitives themed from design tokens
src/features/<f>/     actions.ts, queries.ts, schemas.ts (zod), types.ts
src/lib/supabase/     server.ts, client.ts, middleware.ts (@supabase/ssr)
src/types/database.ts generated
supabase/             migrations/, seed.sql, functions/<name>/index.ts
tests/e2e/            Playwright
```

## Standards
- No `any`. Use zod at every trust boundary: forms, server actions, route handlers and webhooks.
- Use Server Components by default, and `"use client"` only where interactivity needs it.
- Use `@supabase/ssr` clients, and refresh the session in middleware. Check auth on the server with `supabase.auth.getUser()`, not `getSession()`.
- The service-role key lives only in server-only modules (`import "server-only"`) or Edge Functions.
- Turn on RLS on every table, with policies named `<table>_<action>_<role>`.
  - Index foreign keys and the columns that policies use.
  - Functions that need `security definer` must also set `search_path = ''`.
- Theme: design tokens become CSS variables, and the Tailwind theme reads those variables. Dark mode uses `class`.
- RTL, when the UI language needs it:
  - `<html dir="rtl" lang=...>`.
  - Logical utilities (`ms-*`, `pe-*`, `start-*`).
  - A font that supports the script, loaded with `next/font`.
- Server actions return `{ ok: true, data } | { ok: false, error: { code, message } }`. Each route segment has an `error.tsx` and a `not-found.tsx`.
- Env vars: `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_ANON_KEY` (or the publishable key), `SUPABASE_SERVICE_ROLE_KEY` (server only) and `NEXT_PUBLIC_SITE_URL`. Keep `.env.example` in sync.

## CI/CD
| Env | Git | Vercel | Supabase |
|---|---|---|---|
| Local | any | `pnpm dev` | `supabase start` or the staging project |
| Preview | PR branches | preview per PR | staging (or a branch per PR) |
| Staging | `branches.integration` | preview of the integration branch | staging |
| Production | `branches.production` | production | production |

Workflows in `templates/stacks/nextjs-supabase/github-workflows/`. Replace `main`/`release` in them with the config's branch names when copying.
1. `ci.yml`: lint → typecheck → test → build. The job is named `ci` so branch protection can require it.
2. `e2e-preview.yml`: Playwright against the Vercel `deployment_status` URL. It needs `VERCEL_AUTOMATION_BYPASS_SECRET` when deployment protection is on.
3. `supabase-migrations.yml`:
   - On a PR: validate with `db reset` and `db lint`.
   - On the integration branch: push to staging.
   - On the production branch: push to production behind the `production` GitHub Environment (required reviewers = the project owner).

GitHub Actions secrets (the user sets them with `gh secret set`; agents never echo values):
- `SUPABASE_ACCESS_TOKEN`
- `SUPABASE_STAGING_PROJECT_ID` and `SUPABASE_STAGING_DB_PASSWORD`
- `SUPABASE_PROD_PROJECT_ID` and `SUPABASE_PROD_DB_PASSWORD`, stored in the `production` Environment
- `VERCEL_AUTOMATION_BYPASS_SECRET`, if previews are protected

Release:
1. QA gives go/no-go on staging.
2. The user approves the release gate.
3. Open a PR from `integration` to `production` titled `release: vX.Y.Z`, and merge it with a merge commit.
4. The production migration waits for the Environment approval.
5. Vercel deploys production.
6. Smoke test, then `gh release create vX.Y.Z --generate-notes --target <production>`.

Rollback:
- App: Vercel instant rollback, then a revert PR.
- DB: a forward-fix migration. Before a risky migration, take a backup (PITR or `supabase db dump`).
