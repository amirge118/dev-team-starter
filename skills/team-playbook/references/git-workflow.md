# Git & GitHub workflow

Branch names below use the config: `<integration>` = `branches.integration`, `<production>` = `branches.production`.

## Branches
- `<integration>`: always deployable; feature PRs merge here. It is staging when the project has a separate production branch.
- `<production>`: production. When it differs from `<integration>`, it is updated only by a `<integration> → <production>` PR after the release gate.
- Work branches from an up-to-date `<integration>`: `feat/<KEY>-<slug>`, `fix/<KEY>-<slug>`, `chore/...`, `docs/...`. `<KEY>` is the tracker issue key (`local` tracker: `T-12`; GitHub Issues: `GH-12`).

## Commits: Conventional Commits
`<type>(<scope>): <imperative summary> [<KEY>]`. Types: feat, fix, chore, docs, refactor, test, ci, perf, build, style.
Breaking change: `feat(api)!: ...` plus a `BREAKING CHANGE:` footer.
Stage files by explicit path (`git add <files>`), never `git add -A`, because other agents may have uncommitted work in other worktrees.

## Pull requests
- Title: `<KEY> <type>(scope): ...`. Body: the stack pack's PR template, or the sections Summary / Changes / Testing / Risks / Rollback.
- Create: `gh pr create --base <integration> --title "..." --body-file .pr-body.md`.
- Review: `gh pr review <n> --approve | --request-changes | --comment --body "..."`.
- Merge (team-lead only): `gh pr merge <n> --squash --delete-branch` once CI is green, QA approved, and the security reviewer approved if routed.
- CI: `gh pr checks <n> --watch`, run as a background command; never `sleep`-poll. Logs: `gh run view <run-id> --log-failed`.
- Remote branches are deleted by `--delete-branch` at merge, not with `git push --delete`. Stale branches are listed and removed in one batch the user approves once.

## Same-account reviews
Agents usually run under the user's GitHub account, and GitHub does not let an author approve their own PR. In that case reviewers post `gh pr review --comment` with a first line of `VERDICT: APPROVED` or `VERDICT: CHANGES REQUESTED`, and the team-lead merges based on that. The other option is for the user to add a second machine account.

## Branch protection (devops, with the user's approval)
```bash
gh api -X PUT repos/{owner}/{repo}/branches/<integration>/protection --input - <<'JSON'
{
  "required_status_checks": { "strict": true, "contexts": ["ci"] },
  "enforce_admins": false,
  "required_pull_request_reviews": { "required_approving_review_count": 0 },
  "restrictions": null,
  "required_linear_history": true,
  "allow_force_pushes": false,
  "allow_deletions": false
}
JSON
```
Repeat for `<production>` when it differs from `<integration>`. Raise `required_approving_review_count` when a second account or human reviewers exist.
