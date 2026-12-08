# Layer: node-typescript

**Verify:** types end to end, lint rules, unsafe input handling, dependency advisories, and the lockfile matching the package manager.

**Essential**
- `tsc --noEmit` (or the framework's typecheck script). Gate: `commands.typecheck`.
- The project's ESLint (or Biome) config. Gate: `commands.lint`.
- The project's test runner (Vitest or Jest; Playwright for e2e). Gate: `commands.test` / `commands.e2e`.

**Recommended**
- `npm audit` / `pnpm audit`, or `osv-scanner` on the lockfile. Gate: `commands.security_scan`.
- `semgrep` with a fixed ruleset (see `python.md` for the metrics note).

**Pitfalls:** scripts named `lint`/`test` that do nothing; a mixed lockfile (npm plus pnpm); type checks that skip `.js` files.
