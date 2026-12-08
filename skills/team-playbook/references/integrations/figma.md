# Integration: Figma

Active when `integrations.figma.enabled` is true. MCP snippet: `templates/project/mcp/figma.json`. The file URL is in `integrations.figma.file_url`.

- Designer: builds variables, components and screens in that file. Before any Figma write, load the Figma skills the environment provides (for example `figma:figma-use`, `figma:figma-generate-library`, `figma:figma-generate-design`, `figma:figma-create-new-file`) and follow them. These come from the separate Figma plugin; if they aren't installed, say so and use the plain connector tools.
- Frontend: before calling `get_design_context`, load `figma:figma-design-to-code` if it is available. Map Figma variables to the tokens in `docs/DESIGN.md`.
- QA: compares UI PRs against Figma screenshots of the same nodes.
- Links: the designer records node links per screen in `docs/DESIGN.md` and attaches them to the tracker issue.

**When disabled:** the designer works code-first. It writes `docs/DESIGN.md` (flows, tokens table, component inventory, states) and a tokens file in the repo, and the frontend builds from that. Nobody asks for Figma.
