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

## Ready for review (before a PR goes to QA)
The author of the branch does this once, right before the handoff. A PR that conflicts with the integration branch costs a whole QA round without anyone looking at the code.
1. Commit your work, run `git fetch origin`, then `git merge origin/<integration>` in the work branch. Merge, don't rebase: a pushed branch that was rebased needs a force push, which is forbidden. If the worktree has no access to the remote, merge the local `<integration>` and say so in the handoff.
2. Resolve each conflict so that both changes keep their intent. If you can't tell what the other change was for, stop and report it.
3. Rerun the gate `commands.*` on the merged result.
4. Fill in the handoff line `Synced with: <integration> @ <short sha>`.

When you may not commit (`approvals.agents_commit_feature_branches` is false), don't merge. Compare `git diff --name-only HEAD...origin/<integration>` with the files you changed, and write `Synced with: not merged (agents may not commit); overlap: <files, or none>`.

After that, sync again only when the PR shows a conflict or CI requires it, not every time the integration branch moves.

## Pull requests
- Title: `<KEY> <type>(scope): ...`. Body: the stack pack's PR template, or the sections Summary / Changes / Testing / Risks / Rollback.
- Create: `gh pr create --base <integration> --title "..." --body-file .pr-body.md`.
- Review: `gh pr review <n> --approve | --request-changes | --comment --body "..."`.
- Merge (team-lead only): `gh pr merge <n> --squash --delete-branch` once CI is green, QA approved, and the security reviewer approved if routed.
- CI: `gh pr checks <n> --watch`, run as a background command; never `sleep`-poll. Logs: `gh run view <run-id> --log-failed`.
- Remote branches are deleted by `--delete-branch` at merge, not with `git push --delete`. Stale branches are listed and removed in one batch the user approves once.

## CI that did not start
A run that failed before any step ran is neither green nor red: the code was not checked. The usual sign is a job with no steps and an annotation such as "The job was not started because recent account payments have failed or your spending limit needs to be increased" (`gh run view <run-id>`).
- Don't rerun it, and don't send the PR back to its author. Only the user can fix billing.
- Tell the user once, with the link to the run, and ask whether merges wait or go ahead on local checks until CI is back. Record the answer with its date in `docs/STATUS.md`; it applies to every PR until CI runs again.
- When the user chose local checks, QA runs every gate `commands.*` on the PR's head commit, and the merge comment says "CI did not run; local checks on <short sha>". QA and security approvals are still required.

## After the merge: remove the worktree
`--delete-branch` leaves the agent's worktree on disk, and dozens of old ones take gigabytes. At the end of a round, the team-lead removes the worktrees of merged work. From the main checkout, for each path in `git worktree list`:
1. **Merged:** `gh pr list --state merged --head <branch> --json number,headRefOid` returns the worktree's `HEAD`. After a squash merge, `git branch --merged` doesn't list the branch.
   An escalated item (team-lead, section 3, step 3) leaves two worktrees that this check misses: the new one is detached, and the old one stopped at an earlier commit. For both, query the item's branch, and accept a `HEAD` that is the PR's `headRefOid` or an ancestor of it (`git merge-base --is-ancestor <HEAD> <headRefOid>`).
2. **Nothing to lose:** `git -C <path> status --porcelain --ignored` lists only things that can be rebuilt, such as `node_modules/` or caches. `git worktree remove` refuses when there are uncommitted files, but it deletes ignored ones (`.env`, local data, run results) without a warning.
3. **Not in use:** the worktree isn't locked, and no running agent or other session works in it.

Then run `git worktree remove <path>`, never with `--force` and never `rm -rf`. A worktree that fails a check stays; list it for the user with the reason.

## "Repository not found"
For a repository you know exists, this usually means that another `gh` account is active on the machine. Don't switch the account: other sessions use it. An agent reports the branch as "ready to push". The team-lead runs that one command with `GH_TOKEN="$(gh auth token --user <owner>)"` and never prints the token.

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
