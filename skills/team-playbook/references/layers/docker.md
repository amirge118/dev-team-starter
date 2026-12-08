# Layer: docker (Dockerfile, Compose)

**Verify:** images pinned by digest, non-root users, dropped capabilities, no secrets in layers or in `environment:` values, network isolation, healthchecks, and image vulnerabilities.

**Essential**
- `docker compose -f <file> config -q`: Compose file validation. Gate: `commands.lint` (needs the Docker CLI).
- `hadolint <Dockerfile>`: Dockerfile lint. Gate: `commands.lint`.

**Recommended**
- `trivy image <ref>`: vulnerabilities in the pinned images (on-demand; pulls the image). `trivy config <dir>` covers Dockerfiles but, per its docs, not Compose files.
- `docker scout` as an alternative image scanner where it is already available.

**Pitfalls:** tags instead of digests (including in helper scripts and probes); `latest`; images that run as root by default; secrets passed through `environment:` instead of files or secrets.
