#!/usr/bin/env python3
"""SessionStart hook for dev-team-starter.

Prints plain-text context (added to Claude's context) describing the project's
dev-team config and any drift between it and the project files. Silent when the
directory is not a project (no git repo and no config).
"""
from __future__ import annotations

import json
import os
import shlex
import sys
import time

PLUGIN_ROOT = os.environ.get("CLAUDE_PLUGIN_ROOT") or os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PLAYBOOK = os.path.join(PLUGIN_ROOT, "skills", "team-playbook", "references")
TRACKERS = {"local", "jira", "linear", "github"}
INTEGRATION_SERVERS = {"figma": "figma", "vercel": "vercel", "supabase": "supabase", "github_mcp": "github"}
TRACKER_SERVERS = {"jira": "atlassian", "linear": "linear"}
CURRENT_SCHEMA = 2

# Layer markers, mirrored in skills/team-playbook/references/layers/README.md.
# A hint only: the hook reports layers that look present but are not declared.
LAYER_SUFFIXES = {
    "shell": (".sh", ".bash"),
    "python": (".py",),
    "postgres": (".sql",),
    "linux-host": (".service", ".timer", ".nft"),
}
LAYER_NAMES = {
    "python": {"pyproject.toml"},
    "node-typescript": {"package.json", "tsconfig.json"},
    "postgres": {"alembic.ini", "schema.prisma"},
    "docker": {"Dockerfile", "compose.yaml", "compose.yml", "docker-compose.yml", "docker-compose.yaml"},
    "linux-host": {"nftables.conf", "squid.conf"},
}
SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "dist", "build", ".next", "vendor", "__pycache__", ".claude", "extras"}
HEALTH_DAYS = 3                 # remind the user after this many days without a health check
BACKLOG_MAX_BYTES = 60_000
MAX_DEPTH = 4
MAX_ENTRIES = 5000


def detect_layers(project: str) -> set:
    found, seen = set(), 0
    base_depth = project.rstrip(os.sep).count(os.sep)
    for root, dirs, files in os.walk(project):
        depth = root.count(os.sep) - base_depth
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS] if depth < MAX_DEPTH else []
        rel = os.path.relpath(root, project).replace(os.sep, "/")
        if rel == ".github/workflows" and any(f.endswith((".yml", ".yaml")) for f in files):
            found.add("github-actions")
        if rel.endswith("supabase/migrations"):
            found.add("postgres")
        for name in files:
            seen += 1
            if seen > MAX_ENTRIES:
                return found
            if name.startswith("requirements") and name.endswith(".txt"):
                found.add("python")
            for layer, names in LAYER_NAMES.items():
                if name in names:
                    found.add(layer)
            for layer, suffixes in LAYER_SUFFIXES.items():
                if name.endswith(suffixes):
                    found.add(layer)
    return found


def read_json(path: str):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh), None
    except FileNotFoundError:
        return None, None
    except (OSError, ValueError) as exc:
        return None, str(exc)


def health_reminder(now: float | None = None) -> str:
    """One line when the team health check is due, else an empty string."""
    folder = os.path.join(os.environ.get("DEV_TEAM_INSIGHTS_DIR") or os.path.expanduser("~/.dev-team-insights"), "health")
    try:
        newest = max((os.path.getmtime(os.path.join(folder, d)) for d in os.listdir(folder)), default=None)
    except OSError:
        newest = None
    days = None if newest is None else int(((now or time.time()) - newest) // 86400)
    if days is not None and days < HEALTH_DAYS:
        return ""
    when = "has never run" if days is None else f"last ran {days} days ago"
    return (f"The team health check {when}. In your first reply, tell the user in one line that /team-health shows stuck work, "
            "rising agent cost and slow approvals; don't run it unasked.")


def main() -> int:
    try:
        event = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        event = {}
    project = os.environ.get("CLAUDE_PROJECT_DIR") or event.get("cwd") or os.getcwd()
    cfg_path = os.path.join(project, ".claude", "dev-team.json")
    cfg, err = read_json(cfg_path)
    is_repo = os.path.exists(os.path.join(project, ".git"))

    if err:
        print(f"dev-team-starter: .claude/dev-team.json exists but is not valid JSON ({err}). The project-setup skill (sync mode) repairs it.")
        return 0
    if cfg is None:
        if is_repo:
            print(
                "dev-team-starter: this project has no .claude/dev-team.json yet. "
                "Team skills need it: project-adopt sets up a repo with existing code, project-setup a new one."
            )
        return 0

    issues = []
    tracker = (cfg.get("tracker") or {}).get("type", "local")
    pack = (cfg.get("stack") or {}).get("pack", "generic")
    if tracker not in TRACKERS:
        issues.append(f"unknown tracker.type '{tracker}'")
    if not os.path.isfile(os.path.join(PLAYBOOK, "stacks", f"{pack}.md")):
        issues.append(f"stack.pack '{pack}' has no reference file")
    if tracker == "jira":
        for key in ("cloud_id", "project_key"):
            if not (cfg.get("tracker") or {}).get(key):
                issues.append(f"tracker.{key} is empty")
    if tracker == "github" and not (cfg.get("tracker") or {}).get("repo"):
        issues.append("tracker.repo is empty for the github tracker (issues are drafted in docs/BACKLOG.md until it is set)")
    schema = cfg.get("schema_version")
    stack = cfg.get("stack") or {}
    layers = stack.get("layers")
    if not isinstance(schema, int) or schema < CURRENT_SCHEMA:
        issues.append(f"config schema_version is {schema}, current is {CURRENT_SCHEMA} (adds stack.layers, environments, commands.security_scan)")
    elif isinstance(layers, list):
        new_layers = sorted(detect_layers(project) - {str(x) for x in layers})
        if new_layers:
            issues.append(f"layers present in the repo but not in stack.layers: {', '.join(new_layers)} (choose their tools per team-playbook references/toolchain.md)")
        if layers and not os.path.isfile(os.path.join(project, "docs", "TOOLING.md")):
            issues.append("docs/TOOLING.md is missing (toolchain not recorded)")
    if tracker == "local" and not os.path.isfile(os.path.join(project, "docs", "BACKLOG.md")):
        issues.append("docs/BACKLOG.md is missing for the local tracker")

    backlog = os.path.join(project, "docs", "BACKLOG.md")
    if tracker == "local" and os.path.isfile(backlog) and os.path.getsize(backlog) > BACKLOG_MAX_BYTES:
        issues.append(f"docs/BACKLOG.md is {os.path.getsize(backlog) // 1000} KB, and agents in worktrees read an old copy of it "
                      "(GitHub Issues is the alternative; the user decides)")
    has_production = any(isinstance(e, dict) and e.get("production") is True for e in (cfg.get("environments") or []))
    if has_production and not (cfg.get("commands") or {}).get("release_verify"):
        issues.append("a production environment exists but commands.release_verify is empty: nothing checks what was released")

    mcp, mcp_err = read_json(os.path.join(project, ".mcp.json"))
    servers = {k.lower() for k in ((mcp or {}).get("mcpServers") or {})}
    if mcp_err:
        issues.append(f".mcp.json is not valid JSON ({mcp_err})")
    enabled = [n for n, v in (cfg.get("integrations") or {}).items() if isinstance(v, dict) and v.get("enabled")]
    wanted = [INTEGRATION_SERVERS[n] for n in enabled if n in INTEGRATION_SERVERS]
    if tracker in TRACKER_SERVERS:
        wanted.append(TRACKER_SERVERS[tracker])
    missing = [s for s in wanted if s not in servers]
    if missing:
        issues.append(f"enabled but not in project .mcp.json: {', '.join(missing)}")
    if not os.path.isfile(os.path.join(project, "docs", "STATUS.md")):
        issues.append("docs/STATUS.md is missing")

    branches = cfg.get("branches") or {}
    gates = [g for g, on in (cfg.get("gates") or {}).items() if on]
    lines = [
        f"dev-team-starter config for '{(cfg.get('project') or {}).get('name') or os.path.basename(project)}': "
        f"tracker={tracker}, stack={pack}, layers={', '.join(str(x) for x in (layers or [])) or 'none'}, "
        f"production environments={', '.join(str(e.get('name')) for e in (cfg.get('environments') or []) if isinstance(e, dict) and e.get('production') is True) or 'none'}, "
        f"mode={(cfg.get('mode') or {}).get('default', 'full')}, "
        f"integration branch={branches.get('integration')}, production branch={branches.get('production')}, "
        f"integrations={', '.join(enabled) or 'none'}, gates={', '.join(gates) or 'none'}, "
        f"language user/docs={(cfg.get('language') or {}).get('user')}/{(cfg.get('language') or {}).get('docs')}."
    ]
    if issues:
        lines.append("Config drift: " + "; ".join(issues) + ". The project-setup skill (sync mode) reconciles this.")
    lines.append(f"Live team state and stored handoffs: python3 -I {shlex.quote(os.path.join(PLUGIN_ROOT, 'tools', 'insights', 'live.py'))} "
                 f"--project {shlex.quote(project)} [--item KEY]")
    reminder = health_reminder()
    if reminder:
        lines.append(reminder)
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(f"dev-team-starter session hook error: {exc}", file=sys.stderr)
        sys.exit(0)
