# Layer catalog

One file per technology layer. A project lists its layers in `stack.layers`, and the toolchain procedure (`../toolchain.md`) reads the matching files. A layer with no file here is still valid: the team researches it from official docs and records the result in the project's `docs/TOOLING.md`. When the same layer shows up in a second project, add a file here.

Each file has the same sections: what to verify, essential tools, recommended tools, environment-only checks, and pitfalls. "Essential" means the layer is not verified without it; "recommended" depends on the project's risk. Exact flags change between releases, so check `--help` or the official docs before wiring a command.

| Layer | Detected by (session-start hook) | File |
|---|---|---|
| `shell` | `*.sh`, `*.bash` | `shell.md` |
| `python` | `*.py`, `pyproject.toml`, `requirements*.txt` | `python.md` |
| `node-typescript` | `package.json`, `tsconfig.json` | `node-typescript.md` |
| `postgres` | `*.sql`, `alembic.ini`, `schema.prisma`, `supabase/migrations/` | `postgres.md` |
| `docker` | `Dockerfile`, `compose.yaml`, `compose.yml`, `docker-compose.yml`, `docker-compose.yaml` | `docker.md` |
| `linux-host` | `*.service`, `*.timer`, `*.nft`, `nftables.conf`, `squid.conf` | `linux-host.md` |
| `github-actions` | `.github/workflows/*.yml` | `github-actions.md` |

Detection is a hint, not a decision. The hook only reports a layer that looks present but is missing from `stack.layers`. The user decides in `project-setup` (sync).
