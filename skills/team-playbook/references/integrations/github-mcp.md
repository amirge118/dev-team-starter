# Integration: GitHub MCP server

Optional; the `gh` CLI covers everything the team does. Enable it (`integrations.github_mcp.enabled`) only if the user prefers MCP tools over the CLI.

- Snippet: `templates/project/mcp/github.json`. It reads `GITHUB_PERSONAL_ACCESS_TOKEN` from the environment. If that variable is empty, the server fails with "Authorization header is badly formatted". `project-setup` checks that the variable is set (without printing it) before enabling the server.
- Fine-grained token scopes: contents, pull requests, issues, workflows, plus administration only if devops must set branch protection.
- Use the same conventions as `git-workflow.md`. When the MCP server and `gh` disagree, trust `gh`.
