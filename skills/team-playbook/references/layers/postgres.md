# Layer: postgres

**Verify:** every schema change is a versioned migration; access rules (roles, grants, RLS) per table; destructive or locking statements; query plans for hot queries; backups and restore.

**Essential**
- The migration tool the project uses (Supabase CLI, Prisma, Alembic, sqitch, plain numbered SQL). Migrations run against a local or disposable database first.
- `EXPLAIN (ANALYZE, BUFFERS)` on a local copy for any new index or hot query. Index changes need this evidence (team-playbook, secure baseline).

**Recommended**
- `squawk`: lint migrations for locking and unsafe operations. Gate: `commands.lint` when the project has migration files.
- `sqlfluff`: SQL style and syntax, if the project writes much raw SQL.
- A restore test (`pg_dump` then restore into a scratch instance) when backups matter.

**Environment-only:** grants, RLS and roles are verified against a local or staging database, never production without approval. A database MCP server counts as a client: the guard asks before destructive SQL.

**Pitfalls:** `DELETE` without `WHERE`; `ALTER TABLE` that rewrites a large table under lock; migrations edited after they were applied; an app role with more grants than it needs.
