#!/usr/bin/env python3
"""What the dev team is doing right now: running agents, open approval prompts, last handoffs.

  python3 -I tools/insights/live.py                    every project with a live log
  python3 -I tools/insights/live.py --project ~/Dev/x  one project
  python3 -I tools/insights/live.py --project ~/Dev/x --item T-12   the stored reports of one item

Reads the log written by hooks/scripts/team_log.py. Read-only. Standard library only.
"""
import argparse
import glob
import json
import os
import re
import sys
import time
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import insights  # noqa: E402

QUIET_MIN = 15            # an agent with no transcript activity for this long may be stuck
GONE_MIN = 120            # after this it is treated as ended without a report
RECENT_H = 24


def data_dir():
    return os.environ.get("DEV_TEAM_INSIGHTS_DIR") or os.path.expanduser("~/.dev-team-insights")


def live_dir(project):
    return os.path.join(data_dir(), "live", re.sub(r"[^A-Za-z0-9]", "-", os.path.realpath(os.path.expanduser(project))))


def read_events(base):
    rows = []
    for name in ("events.jsonl.1", "events.jsonl"):
        path = os.path.join(base, name)
        if os.path.exists(path):
            rows += list(insights.iter_records(path))
    return rows


def read_pending(base):
    out = []
    for path in glob.glob(os.path.join(base, "pending", "*.json")):
        try:
            with open(path, encoding="utf-8") as fh:
                out.append(json.load(fh))
        except (OSError, ValueError):
            continue
    return sorted(out, key=lambda p: p["asked"])


def agent_files(start):
    """(transcript, meta) of an agent, from its parent's transcript path."""
    base = os.path.join(re.sub(r"\.jsonl?$", "", start.get("transcript") or ""), "subagents", "agent-" + start["agent_id"])
    return base + ".jsonl", base + ".meta.json"


def describe(start):
    try:
        with open(agent_files(start)[1], encoding="utf-8") as fh:
            return insights.redact(json.load(fh).get("description") or "", 60)
    except (OSError, ValueError):
        return ""


def running_agents(events, pending, now=None):
    """Agents that started and did not stop, with a state: waiting, working, quiet or gone."""
    now = now or time.time()
    open_runs = {}
    for e in events:
        if e.get("event") == "agent_start":
            open_runs[e["agent_id"]] = e
        elif e.get("event") == "agent_stop":
            open_runs.pop(e["agent_id"], None)
        elif e.get("event") == "session_end":
            open_runs = {k: v for k, v in open_runs.items() if v["session"] != e["session"]}
    waiting = {p["agent_id"]: p for p in pending if p["agent_id"]}
    out = []
    for aid, e in open_runs.items():
        started = insights.parse_ts(e["ts"]).timestamp()
        path = agent_files(e)[0]
        last = max(started, os.path.getmtime(path)) if os.path.exists(path) else started
        idle = (now - last) / 60
        if aid in waiting:
            state, minutes = "waiting", (now - waiting[aid]["asked"]) / 60
        else:
            state, minutes = ("working" if idle < QUIET_MIN else "quiet" if idle < GONE_MIN else "gone"), idle
        out.append({"agent": e["agent"], "agent_id": aid, "state": state, "minutes": round(minutes),
                    "running_min": round((now - started) / 60), "what": describe(e)})
    return out


def project_view(base, now=None):
    now = now or time.time()
    events, pending = read_events(base), read_pending(base)
    name = os.path.basename(events[-1]["project"]) if events else os.path.basename(base)
    agents = running_agents(events, pending, now)
    lines = [f"## {name}"]
    for p in pending:
        lines.append(f"- WAITING FOR YOU {round((now - p['asked']) / 60)} min: {p['agent']} asks for {p['category']} "
                     "(or an approved command is still running)")
    for a in sorted(agents, key=lambda a: a["state"]):
        if a["state"] == "waiting":
            continue
        note = {"working": f"working, {a['running_min']} min so far", "quiet": f"QUIET for {a['minutes']} min: a long command, or stuck",
                "gone": f"no activity for {a['minutes'] // 60} h and no report: ended without a handoff"}[a["state"]]
        lines.append(f"- {a['agent']}: {note}" + (f" · {a['what']}" if a["what"] else ""))
    recent = [e for e in events if e.get("event") == "agent_stop" and e.get("report")
              and now - insights.parse_ts(e["ts"]).timestamp() < RECENT_H * 3600]
    for e in recent[-6:]:
        when = datetime.fromtimestamp(insights.parse_ts(e["ts"]).timestamp()).strftime("%H:%M")
        lines.append(f"- {when} {e['agent']} finished {e['item']}: {e['result'] or 'no result given'}" + ("" if e["complete"] else " (incomplete handoff)"))
    if len(lines) == 1:
        lines.append(f"- nothing running, nothing waiting, no handoff in the last {RECENT_H} hours")
    return "\n".join(lines)


def item_view(base, item):
    paths = sorted(glob.glob(os.path.join(glob.escape(os.path.join(base, "handoffs", re.sub(r"[^\w.-]", "", item))), "*.md")))
    if not paths:
        return f"no stored handoffs for {item}"
    return "\n".join([f"handoffs for {item}, oldest first:"] + paths)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--project", help="project path (default: every project with a live log)")
    ap.add_argument("--item", help="list the stored reports of one item (needs --project)")
    args = ap.parse_args(argv)
    bases = [live_dir(args.project)] if args.project else sorted(glob.glob(os.path.join(data_dir(), "live", "*")))
    if args.item:
        if not args.project:
            ap.error("--item needs --project")
        print(item_view(bases[0], args.item))
        return 0
    bases = [b for b in bases if os.path.isdir(b)]
    if not bases:
        print("no live log yet: it starts with the next session of a project that has .claude/dev-team.json")
    print("\n\n".join(project_view(b) for b in bases))
    return 0


if __name__ == "__main__":
    sys.exit(main())
