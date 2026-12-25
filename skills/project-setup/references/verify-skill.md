# The project's `verify` skill

**Goal:** an agent can see its change work in the running app, not only pass tests. The file is `.claude/skills/verify/SKILL.md` in the project. It replaces the bundled `/verify`, and Claude Code 2.1.286 or later tells Claude to run it before every commit that isn't only docs or tests, so a slow or vague skill costs time on every commit.

## Write it
Work it out by running the app, not by reading. `/run-skill-generator` can record the launch steps. Keep the skill under about 50 lines, with these parts:
1. **When to use it** (frontmatter `description`): before committing a change to code, with the folders it covers.
2. **Checks:** the gate `commands.*`, which of them apply to which files, and which can run in parallel.
3. **See the change:** for each kind of change (page, API, job, script), the exact command that starts the app on demo data and how to look at the result, such as a screenshot or a response. When this takes more than two commands, put them in a script beside `SKILL.md`; the script exits non-zero when the app is broken.
4. **Limits:** what verification must never touch: production environments, real user data, paid APIs, messages to real people. Say what can't be verified without them.
5. **Report:** what was observed, the result of each check, and what was not verified.

## Test it before you hand it over
- Run every command in it from a fresh worktree of the integration branch, the way an agent will.
- Prove that it can fail: point it at a missing page or break one line, and confirm that it reports the failure. Then undo the change.
- Confirm that it stops the servers it started, and that `git status` in the main checkout is unchanged.

Commit the skill with the project so that every worktree and cloud session has it. If `.claude/` is ignored there, tell the user that only sessions on this machine will see it.
