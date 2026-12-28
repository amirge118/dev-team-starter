#!/usr/bin/env python3
"""Live log of the dev team: agents, approval waits and handoffs, per project.

  team_log.py         record one hook event (SubagentStart/Stop, PermissionRequest, PostToolUse,
                      PostToolUseFailure, Stop, SessionEnd). On SubagentStop it also checks that a team
                      agent ended with a complete `handoff` block and sends it back once if not.
  team_log.py alert   async, on PermissionRequest: notify on this computer when the prompt is still open
                      after ALERT_MINUTES.

Writes only to ~/.dev-team-insights/live/<project>/, readable by the user alone:
  events.jsonl            one line per event; no commands or paths, only a command category
  pending/*.json          prompts that are open now
  handoffs/<item>/*.md    the final report of every team agent
Silent for projects without .claude/dev-team.json. Fails open: an error here never stops an agent.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timezone

PLUGIN_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PLUGIN = "dev-team-starter"
ALERT_MINUTES = (5, 30)
ALERT_QUIET_S = 240            # one notification per project in this time, however many prompts are open
MAX_LOG_BYTES = 5_000_000

BUILDERS = {"backend-developer", "frontend-developer"}
REVIEWERS = {"qa-engineer", "security-reviewer"}
OTHERS = {"devops-engineer", "product-manager", "software-architect", "ux-ui-designer"}
RESULTS = {"done", "partial", "blocked", "approved", "changes-requested"}
BASE_FIELDS = ("item", "result", "checks", "next")
EXPLAINED = {              # a finished developer fills these with facts; `none` needs its reason
    "proof": "for each new or changed behavior, how you broke the code and which test then failed; if you have not done it, do it now; "
             "`none, <reason>` when no behavior changed",
    "docs": "the documents you updated because the change made them wrong; if you have not searched for them, do it now; "
            "`none, searched for <words>` when nothing was wrong",
}
HANDOFF = re.compile(r"```handoff[ \t]*\n(.*?)\n[ \t]*```", re.S)
FIELD = re.compile(r"^([a-z_]+):[ \t]*(.*)$")
ITEM = re.compile(r"\b(?:GH-\d+|[A-Z][A-Z0-9]{0,9}-\d+)\b|#\d+")


def insights():
    """The insights module holds the shared redaction and command categories."""
    sys.path.insert(0, os.path.join(PLUGIN_ROOT, "tools", "insights"))
    sys.dont_write_bytecode = True
    import insights as mod
    return mod


def data_dir() -> str:
    return os.environ.get("DEV_TEAM_INSIGHTS_DIR") or os.path.expanduser("~/.dev-team-insights")


def project_root(event: dict) -> str | None:
    """The project that has a team config; a worktree of the project counts as the project."""
    for path in (os.environ.get("CLAUDE_PROJECT_DIR"), event.get("cwd")):
        if not path:
            continue
        path = os.path.realpath(path).split("/.claude/worktrees/")[0]
        while path and path != os.path.dirname(path):
            if os.path.isfile(os.path.join(path, ".claude", "dev-team.json")):
                return path
            path = os.path.dirname(path)
    return None


def live_dir(project: str) -> str:
    return os.path.join(data_dir(), "live", re.sub(r"[^A-Za-z0-9]", "-", project))


def write_private(path: str, text: str, mode: str = "w") -> None:
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    flags = os.O_WRONLY | os.O_CREAT | (os.O_APPEND if mode == "a" else os.O_TRUNC)
    with os.fdopen(os.open(path, flags, 0o600), mode, encoding="utf-8") as fh:
        fh.write(text)


def record(base: str, project: str, event: dict, kind: str, **fields) -> None:
    path = os.path.join(base, "events.jsonl")
    if os.path.exists(path) and os.path.getsize(path) > MAX_LOG_BYTES:
        os.replace(path, path + ".1")
    row = {"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"), "event": kind, "project": project,
           "session": event.get("session_id") or "", "agent_id": event.get("agent_id") or "",
           "agent": short_type(event), **fields}
    write_private(path, json.dumps(row, ensure_ascii=False) + "\n", "a")


def short_type(event: dict) -> str:
    return str(event.get("agent_type") or "").split(":", 1)[-1] or ("agent" if event.get("agent_id") else "lead")


# ---------------------------------------------------------------- open prompts

def pending_path(base: str, event: dict) -> str:
    raw = json.dumps([event.get("session_id"), event.get("agent_id"), event.get("tool_name"), event.get("tool_input")],
                     sort_keys=True, default=str)
    return os.path.join(base, "pending", hashlib.sha256(raw.encode()).hexdigest()[:20] + ".json")


def open_prompts(base: str) -> list:
    folder, out = os.path.join(base, "pending"), []
    for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
        try:
            with open(os.path.join(folder, name), encoding="utf-8") as fh:
                out.append({**json.load(fh), "path": os.path.join(folder, name)})
        except (OSError, ValueError):
            continue
    return sorted(out, key=lambda p: p.get("asked", 0))


def remove(path: str) -> bool:
    try:
        os.remove(path)
        return True
    except FileNotFoundError:
        return False


def on_ask(base, project, event):
    category = insights().command_category(event.get("tool_name") or "?", event.get("tool_input") or {})
    write_private(pending_path(base, event), json.dumps({
        "asked": time.time(), "session": event.get("session_id") or "", "agent_id": event.get("agent_id") or "",
        "agent": short_type(event), "tool": event.get("tool_name") or "?", "category": category}))
    record(base, project, event, "ask", tool=event.get("tool_name") or "?", category=category)


def on_tool_done(base, project, event):
    if not os.path.isdir(os.path.join(base, "pending")):
        return
    exact = pending_path(base, event)
    mine = [p for p in open_prompts(base) if p["session"] == (event.get("session_id") or "")
            and p["agent_id"] == (event.get("agent_id") or "") and p["tool"] == event.get("tool_name")]
    # A hook can rewrite the command between the prompt and the run, so fall back to the oldest prompt of this actor.
    match = next((p for p in mine if p["path"] == exact), mine[0] if len(mine) == 1 else None)
    if match and remove(match["path"]):
        ran = (event.get("duration_ms") or 0) / 1000
        record(base, project, event, "answered", tool=match["tool"], category=match["category"],
               wait_s=round(max(time.time() - match["asked"] - ran, 0), 1), ran_s=round(ran, 1))


def close_prompts(base, event, whole_session=False):
    for p in open_prompts(base):
        if p["session"] == (event.get("session_id") or "") and (whole_session or p["agent_id"] == (event.get("agent_id") or "")):
            remove(p["path"])


# ---------------------------------------------------------------- handoffs

def parse_handoff(text: str) -> dict:
    """The fields of the last `handoff` block; an indented or `- ` line continues the field above it."""
    blocks = HANDOFF.findall(text or "")
    fields, key = {}, None
    for line in blocks[-1].splitlines() if blocks else []:
        m = FIELD.match(line)
        if m:
            key = m.group(1)
            fields[key] = m.group(2).strip()
        elif key and line.strip():
            fields[key] = (fields[key] + "\n" + line.strip()).strip()
    return fields


def required_fields(role: str) -> tuple:
    if role in BUILDERS:
        return BASE_FIELDS + ("branch", "commit", "synced", *EXPLAINED)
    if role in REVIEWERS:
        return BASE_FIELDS + ("findings",)
    return BASE_FIELDS


def parse_causes(value: str) -> dict:
    """`stale-docs 2 (README), weak-test` as {"stale-docs": 2, "weak-test": 1}."""
    out = {}
    for part in re.split(r"[,;\n]", re.sub(r"\([^)]*\)", "", value or "")):
        m = re.match(r"\s*(?:-\s*)?`?([a-z][a-z-]*)`?[\s:=x]*(\d+)?", part.lower())
        if m and m.group(1) != "none":
            out[m.group(1)] = out.get(m.group(1), 0) + int(m.group(2) or 1)
    return out


def handoff_problems(role: str, fields: dict) -> list:
    result = fields.get("result", "").lower()

    def empty(field):
        value = fields.get(field, "")
        return not value or field in EXPLAINED and result == "done" and value.strip(" .`").lower() in ("none", "n/a")

    problems = [f"{f} ({EXPLAINED[f]})" if f in EXPLAINED else f for f in required_fields(role) if empty(f)]
    if result and result not in RESULTS:
        problems.append("result (one of: " + ", ".join(sorted(RESULTS)) + ")")
    if result in ("blocked", "partial") and not fields.get("needs"):
        problems.append("needs (what is missing, and from whom)")
    if role in REVIEWERS and result == "changes-requested":
        known, given = insights().CAUSES, parse_causes(fields.get("causes", ""))
        unknown = [c for c in given if c not in known]
        if unknown or not given:
            problems.append("causes (" + (f"unknown: {', '.join(unknown)}; " if unknown else "") + "for each finding that made you request "
                            "changes, what would have prevented it, as `code count`; codes: " + ", ".join(known) + ")")
    return problems


def handoff_request(role: str, problems: list) -> str:
    lines = "\n".join(f"{f}: ..." for f in required_fields(role))
    return ("Your final report has no complete `handoff` block. Missing: " + ", ".join(problems) + ". The team-lead sees only "
            "your last message, so send the whole report again and end it with this block (write `none` where nothing applies):\n"
            f"```handoff\n{lines}\n```\nThe fields are described in the team playbook, section 3b.")


def waits_for_own_task(event: dict) -> bool:
    """True when a running background task was started by the agent that stops now.

    `background_tasks` lists the tasks of the whole session: the stopping agent itself, other agents and the lead's
    commands. The id of an agent's own task is in its transcript, in the result of the call that started it.
    """
    tasks = [t for t in event.get("background_tasks") or [] if t.get("id") != event.get("agent_id")]
    if not tasks:
        return False
    try:
        with open(event.get("agent_transcript_path") or "", encoding="utf-8", errors="replace") as fh:
            transcript = fh.read()
    except OSError:
        return any(t.get("type") != "subagent" for t in tasks)
    return any(t.get("id") and str(t["id"]) in transcript for t in tasks)


def is_stored(folder: str, suffix: str, report: str) -> bool:
    """True when the last report of this agent for this item is the same text."""
    names = sorted(n for n in os.listdir(folder) if n.endswith(suffix)) if os.path.isdir(folder) else []
    if not names:
        return False
    with open(os.path.join(folder, names[-1]), encoding="utf-8") as fh:
        return fh.read() == report


def on_agent_stop(base, project, event):
    role = short_type(event)
    close_prompts(base, event)
    if role not in BUILDERS | REVIEWERS | OTHERS or not str(event.get("agent_type")).startswith(PLUGIN + ":"):
        record(base, project, event, "agent_stop")
        return None
    text = event.get("last_assistant_message") or ""
    fields = parse_handoff(text)
    problems = handoff_problems(role, fields)
    if problems and waits_for_own_task(event):
        record(base, project, event, "agent_pause")       # it will continue when its background work ends
        return None
    if problems and not event.get("stop_hook_active"):
        record(base, project, event, "handoff_returned", missing=[p.split(" ")[0] for p in problems])
        return {"decision": "block", "reason": handoff_request(role, problems)}
    keys = ITEM.findall(fields.get("item", ""))
    item = re.sub(r"[^\w.-]", "", keys[0]) if keys else "no-item"
    folder, suffix = os.path.join(base, "handoffs", item), f"-{role}-{(event.get('agent_id') or '')[:6]}.md"
    report = insights().redact_text(text) + "\n"
    if is_stored(folder, suffix, report):
        record(base, project, event, "agent_stop", item=item)      # written as text, then sent again through SubagentHandback
        return None
    path = os.path.join(folder, datetime.now().strftime("%Y%m%dT%H%M%S-%f") + suffix)
    write_private(path, report)
    known = insights().CAUSES
    causes = {c: n for c, n in parse_causes(fields.get("causes", "")).items() if c in known}
    record(base, project, event, "agent_stop", item=item, result=fields.get("result", "").lower(), complete=not problems,
           report=path, **({"causes": causes} if causes else {}))
    return None


# ---------------------------------------------------------------- alert

def notify(title: str, body: str) -> None:
    if sys.platform == "darwin":
        cmd = ["osascript", "-e", "on run argv", "-e",
               'display notification (item 1 of argv) with title (item 2 of argv) sound name "Glass"', "-e", "end run", body, title]
    else:
        cmd = ["notify-send", title, body]
    subprocess.run(cmd, capture_output=True, timeout=10, check=False)


def alert(base, project, event, minutes=ALERT_MINUTES, sleep=time.sleep, send=notify):
    path, start = pending_path(base, event), time.time()
    for m in minutes:
        sleep(max(start + m * 60 - time.time(), 0))
        if not os.path.exists(path):
            return
        stamp = os.path.join(base, "last_alert")
        if os.path.exists(stamp) and time.time() - os.path.getmtime(stamp) < ALERT_QUIET_S:
            continue
        write_private(stamp, "")
        prompts = open_prompts(base)
        oldest = prompts[0]
        waited = round((time.time() - oldest["asked"]) / 60)
        try:
            with open(os.path.join(project, ".claude", "dev-team.json"), encoding="utf-8") as fh:
                hebrew = (json.load(fh).get("language") or {}).get("user") == "he"
        except (OSError, ValueError):
            hebrew = False
        name = os.path.basename(project)
        if hebrew:
            send(f"ממתין לאישור: {name}", f"פתוחות {len(prompts)} בקשות. הוותיקה: {oldest['agent']}, {waited} דקות ({oldest['category']})")
        else:
            send(f"Waiting for approval: {name}", f"{len(prompts)} open. Oldest: {oldest['agent']}, {waited} min ({oldest['category']})")
        record(base, project, event, "alert", open=len(prompts), oldest_min=waited)


def main() -> int:
    event = json.loads(sys.stdin.read() or "{}")
    project = project_root(event)
    if not project:
        return 0
    base, name = live_dir(project), event.get("hook_event_name")
    if sys.argv[1:] == ["alert"]:
        alert(base, project, event)
    elif name == "SubagentStart":
        record(base, project, event, "agent_start", transcript=event.get("transcript_path") or "")
    elif name == "SubagentStop":
        out = on_agent_stop(base, project, event)
        if out:
            print(json.dumps(out))
    elif name == "PermissionRequest":
        on_ask(base, project, event)
    elif name in ("PostToolUse", "PostToolUseFailure"):
        on_tool_done(base, project, event)
    elif name == "Stop":
        close_prompts(base, event)
    elif name == "SessionEnd":
        close_prompts(base, event, whole_session=True)
        record(base, project, event, "session_end")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(f"dev-team-starter team log error: {exc}", file=sys.stderr)
        sys.exit(0)
