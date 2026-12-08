# Layer: shell (Bash, POSIX sh)

**Verify:** quoting and word splitting, unchecked failures (`set -euo pipefail` or explicit checks), unsafe temp files, secrets on argv or in logs, scripts that run as root on paths another user controls (symlinks), and idempotency of setup scripts.

**Essential**
- `shellcheck`: static analysis. Gate: `shellcheck -x <files>` in `commands.lint`. Exits non-zero on findings.
- `bash -n <file>`: syntax check, no install needed. Use it when shellcheck is unavailable.

**Recommended**
- `shfmt -d`: formatting diff (gate only if the project adopts a style).
- `bats-core`: unit tests for shell functions, when scripts hold logic worth testing.

**Environment-only:** scripts that need root, systemd or a VM are tested in that environment (rehearsal guest), never against production without approval.

**Pitfalls:** `cmd | grep -q x && bad || ok` passes when `cmd` itself fails; `curl -H "Authorization: Bearer $KEY"` exposes the key in `/proc/<pid>/cmdline`; root `chown`/`tee`/`install -d` on a user-owned path follows symlinks.
