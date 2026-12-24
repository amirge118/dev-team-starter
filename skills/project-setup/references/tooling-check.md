# Tooling check

Run silently. Report only what is missing, one line each, then continue with what works. Check only what the config (or the planned config) needs.

| Tool | Check | If missing |
|------|-------|-----------|
| git + identity | `git --version`, `git config user.name`, `git config user.email` | Ask the user to set their identity. |
| GitHub CLI | `gh auth status` | Ask the user to run `gh auth login` themselves. |
| Python 3 | `python3 --version` | The plugin's safety hooks need it. Without it the hooks are skipped (fail-open), so warn clearly. The `ui-ux-pro-max` module needs it too. |
| gitleaks (optional) | `gitleaks version` | The commit hook falls back to built-in secret patterns. Suggest installing gitleaks for better coverage. |
| Permission mode | Ask which mode the user starts sessions in, including from other launchers | Recommend `auto`. `bypassPermissions` skips the permission checks and is meant only for isolated containers and VMs. See "Auto mode" below. |
| Layer tools | For each layer in `stack.layers`: `<tool> --version` for the essential tools in `team-playbook` `references/layers/<layer>.md` | Don't install. List them for the toolchain step (project-setup 3a), where the user decides. |
| Stack runtime | from the stack pack, e.g. `node -v` + package manager, `python3 -m pip --version`, `go version` | Point to the stack's install docs. |
| Tracker | `jira`: Atlassian connector `getAccessibleAtlassianResources`; `linear`: the Linear connector lists teams; `github`: `gh issue list -R <repo> -L 1` | Suggest connecting it, or fall back to the `local` tracker for now (the user decides). |
| Figma | Figma connector `whoami` | Designer works code-first (see `figma.md`). |
| Vercel | Vercel connector lists projects, or `vercel --version` | Fallback: `vercel` CLI with a `VERCEL_TOKEN` the user sets themselves. |
| Supabase | Supabase connector lists projects; `supabase --version`; `docker info` for a local DB | Use a Supabase development branch instead of a local DB. |

## Auto mode
The team works well in `auto`: a classifier reviews actions instead of prompting for each one. Claude Code reads `autoMode` only from the user's own settings (`~/.claude/settings.json`) or managed settings, and ignores it in the project's `.claude/` files. Changing it affects every project, so show the user the exact edit and apply it only after a yes.
- Keep the literal `"$defaults"` in every `autoMode` list (`environment`, `allow`, `soft_deny`, `hard_deny`). A list without it replaces the built-in rules.
- The working repository and its remotes are trusted by default. Add an `environment` entry only for something else the project needs, such as an internal package registry, and limit the entry to that project's folder.
- Check the result with `claude auto-mode config`.

Never ask the user to paste secrets into the chat. Ask them to set secrets themselves (`gh secret set`, hosting dashboard, shell profile) or to confirm they exist.
