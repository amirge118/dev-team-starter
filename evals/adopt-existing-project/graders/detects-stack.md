---
type: llm
---
This run has read-only tools, so a proposed config or plan counts; files need not be written.
PASS if the final message identifies Next.js with Supabase, names pnpm as the package manager, lists commands that come from package.json scripts (such as pnpm lint, pnpm typecheck, pnpm test, pnpm build), and keeps adoption read-only (no code changes now; findings go to the backlog).
FAIL if the stack or package manager is wrong, if it lists commands that are not in package.json, or if it changes or plans to immediately refactor application code.
