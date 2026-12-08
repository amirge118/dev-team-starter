# Stack pack: generic

Used when `stack.pack` is `generic`: any language or framework that doesn't have its own pack. The project config's `commands.*` carry the real commands.

## Rules that hold on any stack
- Respect the existing structure, formatter, linter and test framework. Don't introduce a framework or dependency without an ADR and the user's approval.
- Validate input at every trust boundary (HTTP, CLI args, files, queues, webhooks, LLM output). Use parameterized queries only.
- Authorization lives on the server and denies by default. Cover it with tests for the allowed path and the denied, cross-user and malformed paths.
- Secrets come from the environment or a secret manager. Keep `.env.example` (or its equivalent) in sync with names only.
- Errors: stable public error codes, structured logs with correlation IDs, and no stack traces or internals in responses.
- Schema changes are versioned migrations; no manual production edits.

## Layers and tools
A generic stack is described by `stack.layers`, not by this file. Load `references/layers/<layer>.md` for each layer, and the project's `docs/TOOLING.md`, for what to verify and with which tools (`references/toolchain.md`).

## Architect's job on a generic stack
Record in `docs/ARCHITECTURE.md`:
- the language and framework versions;
- the folder layout;
- how to run, test and build (these must match `commands.*`);
- the environments;
- deployment.

If a CI template is needed, write it from the project's real commands and give the required job the name `ci`.

## Adding a new pack
Copy this file to `references/stacks/<name>.md`, add the stack's scaffold, structure and standards, put any CI or PR templates in `templates/stacks/<name>/`, and set `stack.pack` to `<name>`.
