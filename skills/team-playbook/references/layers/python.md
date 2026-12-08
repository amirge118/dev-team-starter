# Layer: python

**Verify:** input validation at trust boundaries, file I/O safety (symlinks, atomic writes), error handling, type correctness, and dependency advisories.

**Essential**
- The project's test runner: `pytest`, or stdlib `python3 -m unittest` (no install). Gate: `commands.test`.
- `ruff check`: lint and common bug patterns. Gate: `commands.lint`.

**Recommended**
- `ruff format --check`: formatting, if the project adopts it.
- `mypy` or `pyright`: type checks. Gate: `commands.typecheck`.
- `pip-audit`, or `osv-scanner` on the lockfile: dependency advisories. Gate: `commands.security_scan` when there is a manifest.
- `semgrep scan --metrics=off --error --config <ruleset>`: security patterns. Use a fixed ruleset; `--config auto` sends the project URL to the registry.

**Pitfalls:** test runs write `__pycache__` into the tree (use `python3 -B` for baseline and CI; with `-I` the `PYTHONDONTWRITEBYTECODE` variable is ignored, because isolated mode skips all `PYTHON*` variables); `str.splitlines()` splits on more than `\n` (U+2028, `\x0b`, `\x0c`, `\x1c`, `\x85`); a test that is skipped or a no-op as root gives a false green.
