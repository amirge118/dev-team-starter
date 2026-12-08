# Integration: Supabase

Active when `integrations.supabase.enabled` is true. MCP snippet: `templates/project/mcp/supabase.json`. `project-setup` scopes it to the **staging** project with `?project_ref=<staging_project_ref>`, so the connector cannot reach production by mistake. Add `&read_only=true` for sessions that only investigate.

- Environments: `staging_project_ref` serves local dev, previews and `branches.integration`. `production_project_ref` is touched only by the CI pipeline on `branches.production`, behind a GitHub Environment with required reviewers.
- Schema changes only through migrations in `supabase/migrations/`. Never edit an applied migration; add a forward-fix one.
- Validate locally with `supabase start` + `supabase db reset` when Docker is available. Otherwise use a Supabase development branch.
- After schema changes, run the advisors (security + performance) and fix their findings.
- Paid resources (new projects or branches) need the user's approval. Use `get_cost` / `confirm_cost`.
- The hooks ask before `supabase db push` (except `--dry-run`/`--local`), before MCP migrations or SQL that target `production_project_ref`, and before deleting, pausing or resetting anything.
