# Layer: github-actions

**Verify:** least-privilege `permissions`, actions pinned by commit SHA, no secrets exposed to forked PRs, no script injection from `${{ github.event.* }}`, a required job named `ci`, and production deploys behind a protected environment.

**Essential**
- `actionlint`: workflow syntax and expression checks. Gate: `commands.lint`.

**Recommended**
- `zizmor`: security audit of workflows (injection, permissions, pinning). Gate: `commands.security_scan`.

**Pitfalls:** `pull_request_target` with a checkout of the PR head; `permissions: write-all`; tags instead of SHAs for third-party actions.
