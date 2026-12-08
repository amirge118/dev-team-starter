# Integration: Vercel

Active when `integrations.vercel.enabled` is true. MCP snippet: `templates/project/mcp/vercel.json`. Without the connector, fall back to the `vercel` CLI with a `VERCEL_TOKEN` that the user sets themselves.

- Environments: every PR and `branches.integration` get preview deployments. Set the project's Production Branch to `branches.production` (Project → Settings → Git) so only that branch reaches production.
- Env vars are set per environment (Preview / Production) in the dashboard or CLI by the user or devops. Never print the values.
- QA runs e2e against the preview URL from the deployment, not against a guessed URL.
- Rollback: Vercel instant rollback to the previous production deployment, then a revert PR on `branches.production`.
- Needs user approval (the hooks also ask): any production deploy, promote, rollback, domain/DNS change, project deletion or env-var removal.
