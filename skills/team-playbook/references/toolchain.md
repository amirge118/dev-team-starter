# Toolchain: choose the tools that prove the work

## Goal and reason
**Goal:** every project runs on a toolchain chosen deliberately, per technology layer, before the team builds or reviews anything.

**Reason:** the team's output is only as trustworthy as the checks it can run. A review without its tool is a reading, not a verification: a shell script nobody linted, a firewall rule nobody parsed, a migration nobody explained, an image nobody scanned. Agents work from what is installed and configured. If nobody chooses the tools, each agent falls back to reading code and the gaps stay invisible. Choosing the toolchain early is cheap; discovering after a release that a whole layer was never checked is not.

This is a method, not a list of every tool you will ever use. The plugin ships a short catalog per layer (`references/layers/`). Each project records its own choices in `docs/TOOLING.md` and wires the ones that gate work into `commands.*`.

## What lives where
| What | Where | Changes when |
|---|---|---|
| The method (this file) and the per-layer catalog | Plugin: `references/toolchain.md`, `references/layers/<layer>.md` | A layer gets a better tool, or a new layer appears in several projects |
| The project's layers | `.claude/dev-team.json` → `stack.layers` | A technology is added or removed (via an ADR) |
| The chosen tools, their status and why | Project: `docs/TOOLING.md` | A tool is added, dropped, installed or deferred |
| The checks that gate every PR | `commands.lint`, `typecheck`, `test`, `e2e`, `build`, `security_scan` | A tool is wired in or out |
| Checks that only run inside an environment (VM, cluster) | `docs/TOOLING.md`, "Environment checks" table | The environment changes |

## When it runs (not every session)
1. **Setup or adoption:** full discovery (the procedure below).
2. **A new technology:** the architect's ADR that introduces it also adds the layer to `stack.layers`, adds rows to `docs/TOOLING.md`, and proposes any new `commands.*`. This is part of that ADR's Definition of Done.
3. **Drift:** at session start, the hook compares the layer markers in the repo (for example `*.sh`, `Dockerfile`, `*.service`, `migrations/`) with `stack.layers` and prints one line when a layer looks new. Run `project-setup` (sync) to handle it. Nothing else runs automatically.

The user does not have to remember to update the toolchain; the ADR rule and the drift line carry it.

## Procedure
1. **Layers.** List the project's layers from the scan or the PRD. Use the names in `references/layers/README.md`. For a layer with no file there, use its name anyway, and research it (step 2).
2. **Candidates.** For each layer, read `references/layers/<layer>.md`. Take the **essential** tools and any **recommended** tool that fits the project's risk. For a layer with no reference, find the current standard linters, scanners and test tools from official docs or Context7 (`tech-currency` when installed). Never pick from memory alone.
3. **Check what's installed.** Run each tool's `--version` silently. Don't install anything yet.
4. **Propose one table** to the user: layer, tool, purpose, installed?, install command, cost and trade-off (download size, network use, telemetry, licence), and the `commands.*` slot or environment where it runs. Mark each one gate (wired into `commands.*`), on-demand (reviewers run it when relevant) or environment-only.
5. **The user decides.** Installing a tool adds a dependency: ask first, and install only what was approved. Record rejected and deferred tools too, with the reason.
6. **Wire.** Put the gate commands into `commands.*`, chaining with `&&` when a slot holds several tools. Each command must exit non-zero on findings and must not write into the source tree (for example `python3 -B`, no auto-fix flags). Run each once and record the result in the baseline.
7. **Record** `docs/TOOLING.md` from the template below.

## Rules for agents
- Run the gate `commands.*` before every handoff, and the on-demand tools that match what you changed (see `docs/TOOLING.md`).
- If a tool you need is listed but not installed, say so in the handoff as a check that did not run. Never claim the coverage, and never install it yourself. The team-lead asks the user.
- If you find yourself verifying something by reading because no tool covers it, propose a tool in the handoff (`Next:` or Assumptions). The team-lead batches these proposals into the next setup sync.
- Never run a tool against an environment whose `environments[].production` is `true` without the user's approval. The guard asks for any command matching that environment's `access_patterns`.

## `docs/TOOLING.md` template
```markdown
# Toolchain

Layers: <stack.layers>. Last reviewed: <YYYY-MM-DD>.

| Layer | Tool | Purpose | Status | Runs as | Command |
|---|---|---|---|---|---|
| shell | shellcheck | static analysis of Bash | installed 0.x | gate (`commands.lint`) | `shellcheck ...` |
| docker | trivy | image vulnerabilities | installed | on-demand | `trivy image <ref>` |
| linux-host | systemd-analyze | unit hardening score | in guest only | environment-only | `systemd-analyze security <unit>` |

## Environment checks
| Environment | Check | Command | Who runs it | Approval |
|---|---|---|---|---|

## Rejected or deferred
| Tool | Layer | Reason | Revisit when |
|---|---|---|---|
```
