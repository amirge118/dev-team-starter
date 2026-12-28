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
from concurrent.futures import ThreadPoolExecutor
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
MIN_CAUSES = 5             # causes of rejection before one of them can be called repeated
TOP_CAUSE = 0.3
REWORK_DAYS = 7
SEVERITIES = ("high", "medium", "choice")
BUILDERS = {"backend-developer", "frontend-developer"}
REJECTED = {"CHANGES REQUESTED", "BLOCKED", "NO-GO"}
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


def merged_items(sessions, aliases):
    """{(project, item): time of its first merge}, with PR numbers and second names mapped to the item."""
    merged = {}
    for s in sessions:
        for key, when in s["_prs_merged"].items():
            for item in aliases.get(s["project"], {}).get(key, [key]):
                merged[(s["project"], item)] = min(when, merged.get((s["project"], item), when))
    return merged


def merged_without_approval(sessions, agents, aliases, lo, hi):
    """Items a developer agent built that were merged in the period although the last review before the merge was not an approval."""
    def items_of(project, keys):
        return {i for k in keys if k for i in aliases.get(project, {}).get(k, [k])}

    def with_siblings(project, items):
        """Items merged in one PR share its reviews."""
        return items.union(*(group for group in aliases.get(project, {}).values() if items & set(group)))

    def verdicts_for(run, item):
        """[(time, verdict)]: the line that names the item or its PR, otherwise the first line of the report."""
        for when, lines in run["_verdict_log"]:
            named = [v for v, keys in lines if item in with_siblings(run["project"], items_of(run["project"], keys))]
            yield when, (named or [lines[0][0]])[0]

    merged, runs = merged_items(sessions, aliases), defaultdict(list)
    for a in agents:
        keys = [a["item"]] if a["type"] in BUILDERS else [a["item"], *a["issue_keys"].split()] if a["type"] in insights.REVIEW_TYPES else []
        items = items_of(a["project"], keys)
        for item in with_siblings(a["project"], items) if a["type"] in insights.REVIEW_TYPES else items:
            runs[(a["project"], item)].append(a)
    out = []
    for (project, item), when in sorted(merged.items()):
        before = [a for a in runs[(project, item)] if insights.parse_ts(a["start"]) and insights.parse_ts(a["start"]) < when]
        if not lo <= when < hi or not any(a["type"] in BUILDERS for a in before):
            continue
        reviews = [a for a in before if a["type"] in insights.REVIEW_TYPES]
        last = {}
        for t, kind, verdict in sorted((t, a["type"], v) for a in reviews for t, v in verdicts_for(a, item)
                                       if t and insights.parse_ts(t) <= when):
            last[kind] = verdict
        rejected = [kind for kind, verdict in sorted(last.items()) if verdict in REJECTED]
        why = ("no review" if not reviews else f"{rejected[0]} rejected it last" if rejected
               else "no QA review" if not any(a["type"] == "qa-engineer" for a in reviews) else "" if "qa-engineer" in last else "review without a verdict")
        if why:
            out.append({"project": project, "item": item, "why": why})
    return out


def cause_counts(events, lo, hi):
    """{cause: count} of the rejected reviews in the live log, most frequent first."""
    total = Counter()
    for e in events:
        if e.get("causes") and within(e["ts"], lo, hi):
            total.update(e["causes"])
    return dict(total.most_common())


def quality_findings(causes, unapproved, prs):
    out, by_project = [], defaultdict(list)
    for p in prs:
        by_project[p["project"]].append(p["ci"])
    for project, states in sorted(by_project.items()):
        for state, what, do in (("not started", "had CI that never started", "fix the cause first, usually billing or the spending limit: no automatic check protects a merge until then"),
                                ("red", "had red CI", "read the failing job; the playbook asks for green CI before a merge")):
            if states.count(state):
                out.append(("high", f"{project}: {states.count(state)} of {len(states)} merged PRs {what}", do))
    if unapproved:
        names = ", ".join(f"{r['project']} {r['item']} ({r['why']})" for r in unapproved[:8]) + (f" and {len(unapproved) - 8} more" if len(unapproved) > 8 else "")
        out.append(("high", f"{len(unapproved)} items were merged without an approving review that the transcripts show: {names}",
                    "check each one: a review outside the team, or a fix that nobody reviewed again"))
    total, top = sum(causes.values()), next(iter(causes), "")
    if total >= MIN_CAUSES and causes[top] / total >= TOP_CAUSE:
        out.append(("medium", f"{causes[top]} of {total} causes of rejection were `{top}`", insights.CAUSES.get(top, "")))
    return out


def quality_section(now, prev, github, unreadable):
    """Report lines; `now` and `prev` hold causes, unapproved and prs of each period."""
    rows = [["items merged without an approving review", len(now["unapproved"]), len(prev["unapproved"])]]
    if github:
        rows += [["merged PRs", len(now["prs"]), len(prev["prs"])]]
        rows += [[f"merged with CI {label}", *(sum(p["ci"] in states for p in q["prs"]) for q in (now, prev))]
                 for label, states in (("never started", ("not started",)), ("red", ("red",)), ("missing", ("none",)))]
        rows += [[f"fix PRs that repaired a PR of the {REWORK_DAYS} days before", *(sum(bool(p["repairs"]) for p in q["prs"]) for q in (now, prev))]]
    rows += [[f"rejected because of `{c}`", now["causes"].get(c, 0), prev["causes"].get(c, 0)] for c in insights.CAUSES if now["causes"].get(c) or prev["causes"].get(c)]
    L = ["## Quality control", insights.table(["measure", "now", "before"], rows)]
    if not github:
        L.append("CI and repairs after the merge are not shown: run with `--github`.\n")
    if unreadable:
        L.append(f"GitHub could not be read for: {', '.join(unreadable)}.\n")
    return L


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
    return sorted(out, key=lambda f: SEVERITIES.index(f[0]))


def render(days, now_ts, projects, now, prev, asks, looping, stalled, handoffs, found, quality=()):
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
    L += quality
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
    ap.add_argument("--github", action="store_true", help="also read merged PRs and their CI with `gh` (read-only)")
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
    aliases = {os.path.basename(p): insights.item_aliases(p, oldest) for p in projects}
    log = [e for p in projects for e in live.read_events(live.live_dir(p))]
    with ThreadPoolExecutor(4) as pool:
        prs = dict(zip(projects, pool.map(lambda p: insights.merged_prs(p, oldest - timedelta(days=REWORK_DAYS)), projects))) if args.github else {}
    quality = [{"causes": cause_counts(log, a, b), "unapproved": merged_without_approval(sessions, agents, aliases, a, b),
                "prs": [r for rows in prs.values() for r in rows or [] if a <= r["merged"] < b]} for a, b in ((mid, now_ts), (oldest, mid))]
    found = findings(now, prev, asks, looping, stalled, handoffs, reverts(projects, mid), settings) + quality_findings(**quality[0])
    found.sort(key=lambda f: SEVERITIES.index(f[0]))
    report = render(args.days, now_ts, projects, now, prev, asks, looping, stalled, handoffs, found,
                    quality_section(*quality, args.github, [os.path.basename(p) for p, rows in prs.items() if rows is None]))
    out = os.path.join(live.data_dir(), "health", now_ts.strftime("%Y%m%d-%H%M%S"))
    os.makedirs(out, mode=0o700, exist_ok=True)
    with open(os.path.join(out, "report.md"), "w", encoding="utf-8") as fh:
        fh.write(report + "\n")
    with open(os.path.join(out, "numbers.json"), "w", encoding="utf-8") as fh:
        json.dump({"days": args.days, "projects": projects, "now": now, "before": prev, "approvals": asks, "looping": looping,
                   "stalled": stalled, "handoffs": handoffs, "quality": dict(zip(("now", "before"), quality))}, fh, indent=2, default=str)
    print(report + f"\n\nSaved in {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
