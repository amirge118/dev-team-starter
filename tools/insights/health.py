#!/usr/bin/env python3
"""Team health check: what got worse, what is stuck and which approvals add nothing. Run it every few days.

  python3 -I tools/insights/health.py                      the last 4 days against the 14 days before them, every team project
  python3 -I tools/insights/health.py --days 7 --project ~/Dev/x

Prints a short Markdown report and saves it with its numbers in ~/.dev-team-insights/health/<time>/.
Read-only towards transcripts and repositories. Standard library only.
"""
import argparse
import glob
import json
import os
import statistics
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import insights  # noqa: E402
import live  # noqa: E402

BASELINE_DAYS = 14          # what the last days are compared with

# Thresholds. A finding needs enough runs behind it, so a single long run does not raise an alarm.
RISE = 1.3                 # median cost or time per round grew by 30%
MIN_RUNS = 5               # runs of one agent type in each period
LONG_WAIT_S = 600
ERROR_SHARE = 0.12         # share of an agent type's tool calls that failed
MIN_CALLS = 100
MAX_REJECTIONS = 2         # CHANGES REQUESTED on one item
STALLED_DAYS = 3
FIRST_PASS = 0.7
FIRST_PASS_LOW = 0.5
MIN_REVIEWED = 5
BIG_CONTEXT_SHARE = 0.2
HANDOFF_COMPLETE = 0.9
TRUST_MIN_ASKS = 20        # see skills/team-playbook/references/trust.md

# (class, reversible, what opens it). First match wins; anything unknown stays with the user.
ASK_CLASSES = [
    ("protected push", False, "", lambda e: "protected branch" in e["reason_code"]),
    ("push or open a PR", True, "approvals.agents_push_and_open_prs", lambda e: "pushing or opening a PR" in e["reason_code"]),
    ("commit on a feature branch", True, "approvals.agents_commit_feature_branches", lambda e: "committing is not" in e["reason_code"]),
    ("production", False, "", lambda e: "PRODUCTION" in e["reason_code"]),
    ("possible secret", False, "", lambda e: "secret" in e["reason_code"]),
    ("project pattern", False, "", lambda e: "project guard pattern" in e["reason_code"]),
    ("delete or reset", False, "", lambda e: True),
]


def ask_class(event):
    return next((name, rev, key) for name, rev, key, match in ASK_CLASSES if match(event))


def discover_projects(root):
    """Projects with a team config, from the working directories recorded in the transcripts."""
    found = {}
    for d in glob.glob(os.path.join(root, "*")):
        if "--claude-worktrees-" in d:
            continue
        for path in sorted(glob.glob(os.path.join(d, "*.jsonl")), key=os.path.getmtime, reverse=True)[:3]:
            cwd = next((r["cwd"] for _, r in zip(range(40), insights.iter_records(path)) if r.get("cwd")), None)
            if cwd:
                if os.path.isfile(os.path.join(cwd, ".claude", "dev-team.json")):
                    found[os.path.realpath(cwd)] = cwd
                break
    return sorted(found)


def union_hours(events):
    spans = sorted((t, t + timedelta(seconds=e["wait_s"])) for e in events if e["wait_s"] and (t := insights.parse_ts(e["ts"])))
    total, end = 0.0, None
    for a, b in spans:
        if end is None or a > end:
            total += (b - a).total_seconds()
        elif b > end:
            total += (b - end).total_seconds()
        end = b if end is None else max(end, b)
    return total / 3600


def within(value, lo, hi):
    ts = insights.parse_ts(value)
    return bool(ts and lo <= ts < hi)


def agent_stats(runs):
    """Cost and minutes are per round: a resumed agent does several rounds in one run."""
    costs = [a["est_cost_usd"] / a["rounds"] for a in runs if a["est_cost_usd"] is not None]
    calls = sum(a["tool_calls"] for a in runs)
    return {"runs": len(runs), "rounds": sum(a["rounds"] for a in runs),
            "minutes": round(statistics.median(a["active_min"] / a["rounds"] for a in runs), 1),
            "cost": round(statistics.median(costs), 2) if costs else None, "calls": calls,
            "errors": round(sum(a["tool_errors"] for a in runs) / calls, 3) if calls else 0.0,
            "asks": sum(a["hook_asks"] for a in runs), "rewrites": round(sum(a["slow_step_rewrites"] for a in runs) / len(runs), 1),
            "model": " + ".join(f"{m} ({n})" for m, n in Counter(a["model_used"] for a in runs).most_common()),
            "models": sorted({a["model_used"] for a in runs})}


def rise_cause(p, n):
    """What else changed between the two periods: (addition to the finding, what to do)."""
    notes, do = [], "compare the size of the items and the briefs of both periods"
    if n["rewrites"] >= 0.5 and n["rewrites"] >= RISE * p["rewrites"]:
        notes.append(f"steps over 5 minutes made it write its whole context again {n['rewrites']} times per run, {p['rewrites']} before")
        do = "find the long commands (usually the full test suite) and split them into parts under 4 minutes"
    if n["models"] != p["models"]:
        notes.append(f"the model changed from {p['model']} to {n['model']}, so part of the rise may come from it")
    return "".join("; " + x for x in notes), do


def period(sessions, agents, events, lo, hi):
    """The numbers of one period. Agents and prompts count by their own start; sessions by their last activity."""
    ags = [a for a in agents if within(a["start"], lo, hi)]
    asks = [e for e in events if e["kind"] == "hook_ask" and within(e["ts"], lo, hi)]
    ses = [s for s in sessions if within(s["end"], lo, hi)]
    reviewed = [i for i in insights.item_rows(sessions, ags) if i["verdicts"]]
    types, by_project, first_pass = defaultdict(list), defaultdict(list), {}
    for a in ags:
        types[a["type"]].append(a)
        by_project[f"{a['project']} {a['type']}"].append(a)
    for project in {i["project"] for i in reviewed}:
        mine = [i for i in reviewed if i["project"] == project]
        first_pass[project] = {"items": len(mine), "share": insights.first_pass_share(mine)}
    reqs = sum(s["requests_main"] for s in ses)
    return {"days": round((hi - lo).total_seconds() / 86400), "agent_runs": len(ags),
            "agent_cost": round(sum(a["est_cost_usd"] or 0 for a in ags), 2),
            "asks": len(asks), "asks_rejected": sum(e["outcome"] == "rejected" for e in asks),
            "wait_h": round(union_hours(asks), 1), "waits_over_10min": sum((e["wait_s"] or 0) > LONG_WAIT_S for e in asks),
            "reviewed_items": len(reviewed), "first_pass": insights.first_pass_share(reviewed), "first_pass_by_project": first_pass,
            "big_context": round(sum(s["large_ctx_requests"] for s in ses) / reqs, 3) if reqs else None,
            "types": {t: agent_stats(r) for t, r in types.items()}, "by_project": {k: agent_stats(r) for k, r in by_project.items()}}


def project_approvals(projects):
    """{project name: its approvals.* settings}."""
    out = {}
    for p in projects:
        try:
            with open(os.path.join(p, ".claude", "dev-team.json"), encoding="utf-8") as fh:
                out[os.path.basename(p)] = json.load(fh).get("approvals") or {}
        except (OSError, ValueError, AttributeError):
            out[os.path.basename(p)] = {}
    return out


def approvals(events, lo, settings):
    """Per class of prompt: how often it asked, how often the answer was no, and what the data allows.

    A class that a setting opens counts only the projects where it is still closed.
    """
    rows = defaultdict(lambda: {"asked": 0, "rejected": 0, "wait_min": 0.0, "projects": set()})
    for e in events:
        if e["kind"] == "hook_ask" and insights.parse_ts(e["ts"]) and insights.parse_ts(e["ts"]) >= lo:
            kind = ask_class(e)
            if kind[2] and (settings.get(e["project"]) or {}).get(kind[2].split(".")[-1]) is True:
                continue
            r = rows[kind]
            r["projects"].add(e["project"])
            r["asked"] += 1
            r["rejected"] += e["outcome"] == "rejected"
            r["wait_min"] += (e["wait_s"] or 0) / 60
    out = []
    for (name, reversible, key), r in sorted(rows.items(), key=lambda x: -x[1]["wait_min"]):
        # Rule of three: after n answers with no rejection, the real rejection rate is below 3/n with 95% confidence.
        bound = min(1.0, 3 / r["asked"]) if not r["rejected"] else None
        if not reversible:
            advice = "stays with you; narrow the pattern if it asks for harmless commands"
        elif r["rejected"]:
            advice = "keep asking: you said no at least once"
        elif r["asked"] < TRUST_MIN_ASKS:
            advice = f"keep measuring ({r['asked']} of {TRUST_MIN_ASKS})"
        else:
            advice = f"can be opened: {key} in {', '.join(sorted(r['projects']))}"
        out.append({"class": name, "reversible": reversible, "bound": bound, "advice": advice, "asked": r["asked"],
                    "rejected": r["rejected"], "wait_min": round(r["wait_min"])})
    return out


def items_not_passing(sessions, agents, now):
    """Items rejected again and again, and items whose agents stopped without a merge."""
    window = [a for a in agents if within(a["start"], now - timedelta(days=BASELINE_DAYS), now)]
    last = {}
    for a in window:
        key = (a["project"], a["item"])
        last[key] = max(last.get(key, ""), a["end"] or a["start"])
    looping, stalled = [], []
    for i in insights.item_rows(sessions, window):
        if i["merged"] or i["item"].startswith("#"):
            continue
        rejections = i["verdicts"].count("CHANGES REQUESTED")
        idle = (now - insights.parse_ts(last[(i["project"], i["item"])])).days
        row = {"project": i["project"], "item": i["item"], "rejections": rejections, "idle_days": idle,
               "last_verdict": i["verdicts"][-1] if i["verdicts"] else "", "cost": round(i["agent_cost"], 2)}
        if rejections >= MAX_REJECTIONS:
            looping.append(row)
        elif idle >= STALLED_DAYS and set(i["by_type"].replace(",", " ").split()) & {"backend-developer", "frontend-developer", "devops-engineer"}:
            stalled.append(row)
    return looping, stalled


def reverts(projects, lo):
    """{project: number of reverts on its integration branch since `lo`}."""
    counts = {os.path.basename(p): len([s for s in insights.integration_subjects(p, lo) if insights.REVERT_TITLE.search(s[1])]) for p in projects}
    return {p: n for p, n in counts.items() if n}


def handoff_stats(projects, lo):
    stops = [e for p in projects for e in live.read_events(live.live_dir(p)) if "complete" in e and insights.parse_ts(e["ts"]) >= lo]
    waits = [e["wait_s"] for p in projects for e in live.read_events(live.live_dir(p))
             if e.get("event") == "answered" and insights.parse_ts(e["ts"]) >= lo]
    return {"handoffs": len(stops), "complete": round(sum(e["complete"] for e in stops) / len(stops), 2) if stops else None,
            "exact_waits": len(waits), "exact_wait_h": round(sum(waits) / 3600, 1)}


def findings(now, prev, asks, looping, stalled, handoffs, reverted, settings):
    """(severity, what, what to do), most severe first."""
    out = []
    names = lambda rows: ", ".join(f"{r['project']} {r['item']}" for r in rows[:6]) + (f" and {len(rows) - 6} more" if len(rows) > 6 else "")  # noqa: E731
    if now["wait_h"] >= 2 or now["waits_over_10min"] >= 3:
        top = asks[0] if asks else None
        out.append(("high", f"Work waited {now['wait_h']} h for approvals ({now['waits_over_10min']} prompts over 10 min)",
                    f"start with `{top['class']}`: {top['asked']} prompts, {top['wait_min']} min; {top['advice']}" if top else ""))
    for project, n in sorted(reverted.items()):
        opened = [k for k, v in (settings.get(project) or {}).items() if v is True]
        out.append(("high", f"{project}: {n} reverted on the integration branch",
                    "find what the reviews missed" + ("; per references/trust.md, set approvals.lead_merges_to_integration back to false until it is clear"
                                                      if "lead_merges_to_integration" in opened else "")))
    if looping:
        out.append(("high", f"{len(looping)} items were rejected {MAX_REJECTIONS}+ times and are not merged: {names(looping)}",
                    "read the stored handoffs, then fix the brief or split the item before another round"))
    if stalled:
        out.append(("medium", f"{len(stalled)} items had developer work and no merge for {STALLED_DAYS}+ days: {names(stalled)}",
                    "merge, continue or close each one"))
    # Compared inside one project: another project's agents cost more or less for reasons of its own.
    for name, n in sorted(now["by_project"].items()):
        p = prev["by_project"].get(name)
        if p and n["runs"] >= MIN_RUNS and p["runs"] >= MIN_RUNS:
            rises = [f"{label} from {p[f]} to {n[f]}" for f, label in (("cost", "cost ($)"), ("minutes", "active minutes"))
                     if n[f] and p[f] and n[f] >= RISE * p[f]]
            if rises:
                cause, do = rise_cause(p, n)
                out.append(("medium", f"{name}: the median round rose in {' and '.join(rises)} ({p['runs']} runs before, {n['runs']} now){cause}", do))
    for t, n in now["types"].items():
        if n["calls"] >= MIN_CALLS and n["errors"] >= ERROR_SHARE:
            out.append(("medium", f"{t}: {n['errors']:.0%} of {n['calls']} tool calls failed", "look for a repeated wrong command and add it to docs/LESSONS.md"))
    for project, f in sorted(now["first_pass_by_project"].items()):
        if f["items"] >= MIN_REVIEWED and f["share"] < FIRST_PASS:
            out.append(("high" if f["share"] < FIRST_PASS_LOW else "medium",
                        f"{project}: only {f['share']:.0%} of {f['items']} reviewed items passed the first review",
                        "check what the reviewers rejected; repeated causes belong in the brief or the build loop"))
    if now["big_context"] is not None and now["big_context"] >= BIG_CONTEXT_SHARE:
        out.append(("medium", f"{now['big_context']:.0%} of lead requests ran above 250k context", "start a fresh session at the end of each round"))
    if handoffs["complete"] is not None and handoffs["handoffs"] >= MIN_RUNS and handoffs["complete"] < HANDOFF_COMPLETE:
        out.append(("medium", f"{handoffs['complete']:.0%} of {handoffs['handoffs']} handoffs were complete", "see which field is missing in the live log"))
    for a in asks:
        if a["advice"].startswith("can be opened"):
            out.append(("choice", f"`{a['class']}`: {a['asked']} prompts, no rejection, {a['wait_min']} min of waiting", a["advice"] + " (your decision, per project)"))
    return sorted(out, key=lambda f: ("high", "medium", "choice").index(f[0]))


def render(days, now_ts, projects, now, prev, asks, looping, stalled, handoffs, found):
    L = [f"# Team health, {now_ts:%Y-%m-%d}: last {days} days against the {BASELINE_DAYS} before",
         f"Projects: {', '.join(os.path.basename(p) for p in projects) or 'none'}\n", "## Findings"]
    L += [f"{n}. **{sev}**: {what}. Do: {do}." for n, (sev, what, do) in enumerate(found, 1)] or ["Nothing crossed a threshold."]
    pct = lambda v: "n/a" if v is None else f"{v:.0%}"  # noqa: E731
    rows = [[label] + [f"{p[f] / p['days']:.1f}" for p in (now, prev)] for label, f in (
        ("agent runs per day", "agent_runs"), ("agent cost per day ($, list price)", "agent_cost"), ("approval prompts per day", "asks"),
        ("hours per day with an open prompt (upper bound)", "wait_h"), ("prompts over 10 min per day", "waits_over_10min"))]
    rows += [["prompts you rejected", now["asks_rejected"], prev["asks_rejected"]],
            ["passed the first review (items)", f"{pct(now['first_pass'])} ({now['reviewed_items']})", f"{pct(prev['first_pass'])} ({prev['reviewed_items']})"],
            ["lead requests above 250k context", pct(now["big_context"]), pct(prev["big_context"])]]
    L += ["\n## Numbers", insights.table(["measure", "now", "before"], rows)]
    if handoffs["handoffs"] or handoffs["exact_waits"]:
        L.append(f"Live log: {handoffs['handoffs']} handoffs, {pct(handoffs['complete'])} complete; {handoffs['exact_waits']} answered prompts "
                 f"waited {handoffs['exact_wait_h']} h in total, without run time.\n")
    L += ["## Agents (median per round, now / before; all projects together)", insights.table(
        ["agent", "runs", "rounds", "active min", "cost", "context rewrites per run", "failed calls", "prompts"],
        [[t, f"{n['runs']} / {p.get('runs', 0)}", f"{n['rounds']} / {p.get('rounds', 0)}", f"{n['minutes']} / {p.get('minutes', '-')}", f"${n['cost']} / ${p.get('cost', '-')}", f"{n['rewrites']} / {p.get('rewrites', '-')}",
          f"{n['errors']:.0%}", n["asks"]] for t, n in sorted(now["types"].items(), key=lambda x: -x[1]["runs"]) for p in [prev["types"].get(t, {})]])]
    L += ["## Approvals, both periods", insights.table(
        ["kind", "asked", "rejected", "waited min", "real rejection rate below", "what the data allows"],
        [[a["class"], a["asked"], a["rejected"], a["wait_min"], pct(a["bound"]), a["advice"]] for a in asks])]
    if looping or stalled:
        L += [f"## Items that do not pass (last {BASELINE_DAYS} days)", insights.table(
            ["project", "item", "rejections", "last verdict", "idle days", "agent cost"],
            [[r["project"], r["item"], r["rejections"], r["last_verdict"], r["idle_days"], f"${r['cost']}"] for r in looping + stalled])]
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--days", type=int, default=4)
    ap.add_argument("--project", action="append", help="project path (repeatable; default: every project with a team config)")
    ap.add_argument("--projects-root", default=os.path.expanduser("~/.claude/projects"))
    args = ap.parse_args(argv)
    if args.days < 1:
        ap.error("--days must be at least 1")
    now_ts = datetime.now(timezone.utc)
    mid = now_ts - timedelta(days=args.days)
    oldest = mid - timedelta(days=BASELINE_DAYS)
    projects = [os.path.realpath(os.path.expanduser(p)) for p in args.project or discover_projects(args.projects_root)]
    sessions, agents, events, _, _ = insights.collect(projects, args.projects_root, oldest)
    insights.add_git_merges(sessions, projects, oldest)
    now, prev = period(sessions, agents, events, mid, now_ts), period(sessions, agents, events, oldest, mid)
    settings = project_approvals(projects)
    asks = approvals(events, oldest, settings)
    looping, stalled = items_not_passing(sessions, agents, now_ts)
    handoffs = handoff_stats(projects, mid)
    found = findings(now, prev, asks, looping, stalled, handoffs, reverts(projects, mid), settings)
    report = render(args.days, now_ts, projects, now, prev, asks, looping, stalled, handoffs, found)
    out = os.path.join(live.data_dir(), "health", now_ts.strftime("%Y%m%d-%H%M%S"))
    os.makedirs(out, mode=0o700, exist_ok=True)
    with open(os.path.join(out, "report.md"), "w", encoding="utf-8") as fh:
        fh.write(report + "\n")
    with open(os.path.join(out, "numbers.json"), "w", encoding="utf-8") as fh:
        json.dump({"days": args.days, "projects": projects, "now": now, "before": prev, "approvals": asks, "looping": looping,
                   "stalled": stalled, "handoffs": handoffs}, fh, indent=2)
    print(report + f"\n\nSaved in {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
