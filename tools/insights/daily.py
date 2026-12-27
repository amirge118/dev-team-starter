#!/usr/bin/env python3
"""Daily report on the work with the agents, in Hebrew: quality, cost, communication and control. No model, no tokens.

  python3 -I tools/insights/daily.py [--gh-user NAME]          yesterday, and days missed since the last report (up to 7)
  python3 -I tools/insights/daily.py --day 2026-12-26          one day again
  python3 -I tools/insights/daily.py --install 08:00 [--gh-user NAME]    run it every morning (macOS LaunchAgent)
  python3 -I tools/insights/daily.py --uninstall

Writes ~/.dev-team-insights/daily/<day>.html and latest.html, readable by the user alone. `--gh-user` reads GitHub as that
`gh` account; the token is asked from `gh` at run time and never stored. Facts of one day only: trends are in health.py.
Read-only towards transcripts, repositories and GitHub. Standard library only.
"""
import argparse
import os
import plistlib
import re
import shutil
import statistics
import subprocess
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from html import escape

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(os.path.dirname(os.path.dirname(HERE)), "hooks", "scripts")]
import health  # noqa: E402
import insights  # noqa: E402
import live  # noqa: E402
import team_log  # noqa: E402

HISTORY_DAYS = 14          # earlier runs that show what a run of this type usually costs
MIN_HISTORY = 5
MAX_MISSED = 7
TOP_SPENDERS = 5
EXPENSIVE_TIMES = 3        # a run this many times above the usual cost needs a look, from EXPENSIVE_USD up
EXPENSIVE_USD = 3
MANY_ROUNDS = 3
LONG_WAIT_S = 600
LABEL = "com.dev-team-starter.daily-report"

ROLES = {"lead": "מוביל", "backend-developer": "מפתח שרת", "frontend-developer": "מפתח ממשק", "qa-engineer": "בודק איכות",
         "security-reviewer": "מבקר אבטחה", "devops-engineer": "איש תשתיות", "software-architect": "ארכיטקט",
         "product-manager": "מנהל מוצר", "ux-ui-designer": "מעצב", "scout": "סייר"}
CAUSES = {"missed-requirement": "דרישה שלא מולאה", "unclear-brief": "תדריך לא ברור", "input-variant": "קלט בצורה אחרת עקף בדיקה",
          "edge-state": "מצב קצה שלא טופל", "weak-test": "בדיקה חלשה", "stale-docs": "מסמכים לא מעודכנים", "regression": "משהו שעבד נשבר",
          "not-synced": "ענף לא מסונכרן", "access-gap": "פער בהרשאות או באבטחה", "design-gap": "פער מול העיצוב", "other": "סיבה אחרת"}


# ---------------------------------------------------------------- facts

def day_bounds(day):
    """Midnight to midnight, local time."""
    return tuple(datetime(d.year, d.month, d.day).astimezone() for d in (day, day + timedelta(days=1)))


def cost_between(usage, rates, lo, hi):
    """(USD at list price, True when a model without a known price was left out) of the requests in the period."""
    total, partial = 0.0, False
    for when, model, tokens in usage:
        if when and lo <= when < hi:
            cost = insights.actor_cost({model: tokens}, rates)
            partial |= cost is None
            total += cost or 0
    return total, partial


def day_facts(sessions, agents, log, aliases, prs, pending, rates, lo, hi):
    def inside(value):
        return health.within(value, lo, hi)

    history = {}
    for a in agents:
        if a["est_cost_usd"] is not None and insights.parse_ts(a["start"]) and insights.parse_ts(a["start"]) < lo:
            history.setdefault(a["type"], []).append(a["est_cost_usd"])
    spenders, runs, partial = [], 0, False
    for row, who in [(s, "lead") for s in sessions] + [(a, a["type"]) for a in agents]:
        if not any(when and lo <= when < hi for when, _, _ in row["_usage"]):
            continue
        cost, missing = cost_between(row["_usage"], rates, lo, hi)
        partial |= missing
        runs += who != "lead"
        usual = history.get(who, [])
        usual = statistics.median(usual) if len(usual) >= MIN_HISTORY else 0
        spenders.append({"project": row["project"], "who": who, "item": row.get("item", ""), "what": row.get("description", ""), "cost": round(cost, 2),
                         "times": round(cost / usual, 1) if usual else None,
                         "rounds": sum(inside(when) for when, _ in row.get("_verdict_log", []))})
    spenders.sort(key=lambda s: -s["cost"])

    first, rounds = {}, Counter()
    for a in agents:
        if a["type"] in insights.REVIEW_TYPES and a["item"]:
            key = (a["project"], a["item"])
            for when, lines in a["_verdict_log"]:
                rounds[key] += inside(when)
                known = first.setdefault(key, {}).get(a["type"])
                if when and (not known or insights.parse_ts(when) < insights.parse_ts(known[0])):
                    first[key][a["type"]] = (when, lines[0][0])
    reviewed = {k: v.values() for k, v in first.items() if any(inside(when) for when, _ in v.values())}
    passed = sorted(k for k, v in reviewed.items() if all(verdict == "APPROVED" for _, verdict in v))
    today = [e for e in log if inside(e.get("ts"))]
    waits = [e["wait_s"] for e in today if e.get("event") == "answered"]
    stops = [e["complete"] for e in today if "complete" in e]
    return {"runs": runs, "cost": round(sum(s["cost"] for s in spenders), 2), "cost_partial": partial,
            "lead_cost": round(sum(s["cost"] for s in spenders if s["who"] == "lead"), 2), "spenders": spenders,
            "merged": sorted(k for k, when in health.merged_items(sessions, aliases).items() if lo <= when < hi),
            "unapproved": health.merged_without_approval(sessions, agents, aliases, lo, hi),
            "first_passed": passed, "first_failed": sorted(set(reviewed) - set(passed)),
            "review_rounds": {k: n for k, n in sorted(rounds.items()) if n}, "causes": health.cause_counts(log, lo, hi),
            "explained": sum(bool(e.get("causes")) for e in today), "cited": Counter(c for e in today for c in e.get("causes") or {}),
            "returned": sum(e.get("event") == "handoff_returned" for e in today), "handoffs": len(stops), "incomplete": stops.count(False),
            "waits": len(waits), "wait_h": round(sum(waits) / 3600, 1), "long_waits": sum(w > LONG_WAIT_S for w in waits),
            "longest_wait_min": round(max(waits, default=0) / 60),
            "prs": [p for p in prs if lo <= p["merged"] < hi],
            "pending": [{**p, "minutes": round((time.time() - p["asked"]) / 60)} for p in pending]}


# ---------------------------------------------------------------- report

def en(text):
    """English inside a Hebrew line, kept in its own direction."""
    return f"<bdi>{escape(str(text))}</bdi>"


def names(keys, limit=6):
    keys = list(keys)
    return ", ".join(en(f"{p} {i}") for p, i in keys[:limit]) + (f" ועוד {len(keys) - limit}" if len(keys) > limit else "")


def attention(f):
    """Lines (HTML) on what needs a look, most urgent first."""
    out = [f"בקשת אישור ממתינה {duration(p['minutes'])} ב־{en(p['project'])}: {role(p['agent'])} מבקש {en(p['category'])}" for p in f["pending"]]
    for state, what in (("not started", "בלי שה־CI התחיל"), ("red", "כשה־CI נכשל"), ("none", "בלי CI")):
        for project, n in sorted(Counter(p["project"] for p in f["prs"] if p["ci"] == state).items()):
            out.append(f"מיזוגים {what} ב־{en(project)}: {n}")
    why = {"no review": "לא נמצאה ביקורת", "no QA review": "לא נמצאה ביקורת איכות", "review without a verdict": "ביקורת בלי פסק דין"}
    out += [f"משימה {en(r['project'] + ' ' + r['item'])} מוזגה בלי אישור: {why.get(r['why'], 'הביקורת האחרונה דחתה אותה')}" for r in f["unapproved"]]
    out += [f"משימה {en(' '.join(k))} עברה {n} סבבי ביקורת ביום אחד" for k, n in f["review_rounds"].items() if n >= MANY_ROUNDS]
    out += [f"הרצה יקרה: {role(s['who'])} ב־{en((s['project'] + ' ' + s['item']).strip())} עלה {s['cost']:.2f}$, פי {s['times']:g} מהרגיל"
            for s in f["spenders"] if s["times"] and s["times"] >= EXPENSIVE_TIMES and s["cost"] >= EXPENSIVE_USD]
    return out


def good(f):
    out = []
    if f["first_passed"]:
        out.append(f"אושרו כבר בביקורת הראשונה: {names(f['first_passed'])}")
    if f["merged"] and not f["unapproved"]:
        out.append("כל מה שהסוכנים בנו ומוזג קיבל אישור לפני המיזוג")
    if f["handoffs"] and not f["incomplete"] and not f["returned"]:
        out.append(f"כל {f['handoffs']} המסירות בין הסוכנים היו מלאות מההתחלה")
    if f["waits"] and not f["long_waits"]:
        out.append("אף בקשת אישור לא חיכתה יותר מ־10 דקות")
    if f["prs"] and all(p["ci"] == "green" for p in f["prs"]):
        out.append("כל המיזוגים היו עם CI ירוק")
    return out


def duration(minutes):
    return f"{minutes} דקות" if minutes < 90 else f"{minutes / 60:.1f} שעות"


def task(s):
    """What a run worked on; a description usually starts with the item key already."""
    text = s["what"] if s["item"] in s["what"] else f"{s['item']} {s['what']}"
    return f"משימה {en(s['project'] + ' ' + text)}" if text.strip() else f"סשן שלם ב־{en(s['project'])}"


def role(who):
    return ROLES.get(who) or f"סוכן {en(who)}"


def worked(f):
    return bool(f["runs"] or f["cost"] or f["merged"] or f["prs"])


def money(f):
    return ("לפחות " if f["cost_partial"] else "") + f"{f['cost']:.0f}$"


def headline(f):
    if not worked(f):
        return "לא הייתה עבודה עם הסוכנים"
    n = len(attention(f))
    return (f"הרצות: {f['runs']}, עלות: {money(f)}, משימות שמוזגו: {len(f['merged'])}. "
            + ("אין דברים שדורשים תשומת לב" if not n else "דבר אחד דורש תשומת לב" if n == 1 else f"{n} דברים דורשים תשומת לב"))


STYLE = """:root{color-scheme:light dark}body{font:16px/1.6 system-ui,sans-serif;max-width:46rem;margin:2rem auto;padding:0 1rem}
h1{font-size:1.5rem;margin-bottom:0}h2{font-size:1.1rem;margin:1.6rem 0 .3rem}ul{margin:0;padding-inline-start:1.2rem}
.sum{font-size:1.1rem}.warn{border-inline-start:4px solid #d9822b;padding-inline-start:.9rem}.note{opacity:.7;font-size:.9rem}
.scroll{overflow-x:auto}table{border-collapse:collapse;width:100%}td,th{text-align:start;padding:.3rem .5rem;border-bottom:1px solid #8884;vertical-align:top}"""


def section(title, lines, css=""):
    return f'<section class="{css}"><h2>{title}</h2><ul>' + "".join(f"<li>{x}</li>" for x in lines) + "</ul></section>" if lines else ""


def spender_table(f):
    rows = "".join(f"<tr><td>{role(s['who'])}</td><td>{task(s)}</td><td>עלה {s['cost']:.2f}$</td>"
                   f"<td>{'פי ' + format(s['times'], 'g') if s['times'] else 'אין השוואה'}</td></tr>" for s in f["spenders"][:TOP_SPENDERS])
    return '<div class="scroll"><table><tr><th>מי</th><th>מה</th><th>עלות</th><th>לעומת הרגיל</th></tr>' + rows + "</table></div>" if rows else ""


def page(title, body):
    return (f'<!doctype html><html lang="he" dir="rtl"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
            f"<title>{title}</title><style>{STYLE}</style><body>" + "\n".join(b for b in body if b) + "</body></html>\n")


def render(f, day, github, unreadable=()):
    body = [f"<h1>דוח יומי: {day.day}.{day.month}.{day.year}</h1>", f'<p class="sum">{headline(f)}</p>']
    if worked(f) or f["pending"]:
        body.append(section("דורש תשומת לב", attention(f), "warn"))
        body.append(section("מה הלך טוב", good(f)))
        quality = [f"ביקורת ראשונה: {len(f['first_passed'])} מתוך {len(f['first_passed']) + len(f['first_failed'])} משימות עברו"] \
            if f["first_passed"] or f["first_failed"] else ["לא הייתה ביקורת ראשונה של משימה"]
        if f["first_failed"]:
            quality.append(f"נדחו בביקורת הראשונה: {names(f['first_failed'])}")
        if f["causes"]:
            quality.append("סיבות לדחייה: " + ", ".join(f"{CAUSES[c]}: {n}" for c, n in f["causes"].items()))
        quality += [f"תיקון אחרי מיזוג: {en(p['project'] + ' #' + str(p['number']))} תיקן את {en(', '.join('#' + str(n) for n in p['repairs']))}"
                    for p in f["prs"] if p["repairs"]]
        body.append(section("איכות", quality))
        agents_cost = f["cost"] - f["lead_cost"]
        body.append(section("עלות", [f"סך הכול {money(f)} לפי מחירון: מוביל {f['lead_cost']:.0f}$, סוכנים {agents_cost:.0f}$"]
                            + (["חסר מחיר לאחד המודלים, ולכן הסכום חלקי"] if f["cost_partial"] else [])))
        body.append(spender_table(f))
        talk = [f"מסירות בין סוכנים: {f['handoffs']}, הוחזרו להשלמה: {f['returned']}, נשארו חסרות: {f['incomplete']}"] if f["handoffs"] or f["returned"] else ["לא נרשמו מסירות ביומן החי"]
        if f["waits"]:
            talk.append(f"אישורים: {f['waits']} בקשות חיכו יחד {f['wait_h']:g} שעות (כולל לילה), הארוכה ביותר {duration(f['longest_wait_min'])}")
        body.append(section("תקשורת והמתנה", talk))
        control = [f"משימות שמוזגו: {names(f['merged'], 12)}" if f["merged"] else "לא מוזגו משימות"]
        if github:
            control.append(f"מיזוגים ב־{en('GitHub')}: {len(f['prs'])}, מתוכם עם {en('CI')} ירוק: {sum(p['ci'] == 'green' for p in f['prs'])}")
            if unreadable:
                control.append(f"לא נקראו מ־{en('GitHub')}: " + ", ".join(en(p) for p in unreadable))
        body.append(section("בקרה", control))
        body.append('<p class="note">יום אחד מראה עובדות ולא מגמה. ביקורת שנעשתה מחוץ לסשנים לא נראית כאן.</p>')
    return page(f"דוח יומי {day.isoformat()}", body)


# ---------------------------------------------------------------- schedule

def missing_days(folder, today):
    """Yesterday, and the days before it that have no report since the last one."""
    done = [date.fromisoformat(m.group(1)) for n in (os.listdir(folder) if os.path.isdir(folder) else []) if (m := re.fullmatch(r"(\d{4}-\d\d-\d\d)\.html", n))]
    start = max(max(done) + timedelta(days=1), today - timedelta(days=MAX_MISSED)) if done else today - timedelta(days=1)
    return [start + timedelta(days=n) for n in range((today - start).days)]


def launch_agent(at, gh_user, data):
    when = datetime.strptime(at, "%H:%M")
    python = shutil.which("python3", path="/opt/homebrew/bin:/usr/local/bin:/usr/bin") or sys.executable
    return {"Label": LABEL, "ProgramArguments": [python, "-I", "-B", os.path.abspath(__file__), "--notify", *(["--gh-user", gh_user] if gh_user else [])],
            "StartCalendarInterval": {"Hour": when.hour, "Minute": when.minute}, "RunAtLoad": True, "Umask": 0o077,
            "EnvironmentVariables": {"PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin", "DEV_TEAM_INSIGHTS_DIR": data},
            "StandardOutPath": os.path.join(data, "daily", "run.log"), "StandardErrorPath": os.path.join(data, "daily", "run.log")}


def schedule(at, gh_user):
    """Install the job, or remove it when `at` is empty."""
    path, domain = os.path.expanduser(f"~/Library/LaunchAgents/{LABEL}.plist"), f"gui/{os.getuid()}"
    job = launch_agent(at, gh_user, live.data_dir()) if at else None
    subprocess.run(["launchctl", "bootout", f"{domain}/{LABEL}"], capture_output=True, check=False)
    if not job:
        if os.path.exists(path):
            os.remove(path)
        print("removed")
        return 0
    os.makedirs(os.path.join(live.data_dir(), "daily"), mode=0o700, exist_ok=True)
    with open(path, "wb") as fh:
        plistlib.dump(job, fh)
    res = subprocess.run(["launchctl", "bootstrap", domain, path], capture_output=True, text=True, check=False)
    print(f"installed: every day at {at} and at login, {path}" if res.returncode == 0 else f"launchctl failed: {res.stderr.strip()}")
    return res.returncode


def has_remote(project):
    return bool(subprocess.run(["git", "-C", os.path.expanduser(project), "remote"], capture_output=True, text=True, check=False).stdout.strip())


def load(projects_root, gh_user, oldest, prs_since):
    """Everything the reports read: transcripts since `oldest`, the live log, and GitHub merges since `prs_since`."""
    if gh_user:
        res = subprocess.run(["gh", "auth", "token", "--user", gh_user], capture_output=True, text=True, timeout=20, check=False)
        if res.returncode == 0:
            os.environ["GH_TOKEN"] = res.stdout.strip()          # for the read-only gh calls of this process
    projects = health.discover_projects(projects_root)
    sessions, agents, _, _, rates = insights.collect(projects, projects_root, oldest)
    insights.add_git_merges(sessions, projects, oldest)
    with ThreadPoolExecutor(4) as pool:
        prs = dict(zip(projects, pool.map(lambda p: insights.merged_prs(p, prs_since), projects)))
    unreadable = [os.path.basename(p) for p, rows in prs.items() if rows is None and has_remote(p)]
    return {"projects": [os.path.basename(p) for p in projects], "sessions": sessions, "agents": agents, "rates": rates,
            "aliases": {os.path.basename(p): insights.item_aliases(p, oldest) for p in projects},
            "log": [{**e, "project": os.path.basename(p)} for p in projects for e in live.read_events(live.live_dir(p))],
            "pending": [{**e, "project": os.path.basename(p)} for p in projects for e in live.read_pending(live.live_dir(p))],
            "prs": [r for rows in prs.values() for r in rows or []], "github": any(rows is not None for rows in prs.values()), "unreadable": unreadable}


def period_facts(data, lo, hi, project="", pending=False):
    """day_facts for any period, of one project or of all."""
    sessions, agents, log, prs = ([r for r in data[k] if project in ("", r["project"])] for k in ("sessions", "agents", "log", "prs"))
    return day_facts(sessions, agents, log, data["aliases"], prs, data["pending"] if pending else [], data["rates"], lo, hi)


def write_reports(days, projects_root, gh_user, folder):
    """Write the report of each day; returns the facts of the last one."""
    first, facts = day_bounds(days[0])[0], None
    data = load(projects_root, gh_user, first - timedelta(days=HISTORY_DAYS), first - timedelta(days=health.REWORK_DAYS))
    for day in days:
        facts = period_facts(data, *day_bounds(day), pending=day == days[-1])
        text = render(facts, day, data["github"], data["unreadable"])
        for name in (f"{day.isoformat()}.html", "latest.html"):
            team_log.write_private(os.path.join(folder, name), text)
    return facts


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--day", type=date.fromisoformat, help="write this day again")
    ap.add_argument("--gh-user", default="", help="the `gh` account that can read the repositories")
    ap.add_argument("--notify", action="store_true", help="show a notification on this computer")
    ap.add_argument("--install", metavar="HH:MM", help="run every day at this time (macOS)")
    ap.add_argument("--uninstall", action="store_true")
    ap.add_argument("--projects-root", default=os.path.expanduser("~/.claude/projects"))
    args = ap.parse_args(argv)
    if args.install or args.uninstall:
        return schedule(args.install, args.gh_user)
    folder = os.path.join(live.data_dir(), "daily")
    days = [args.day] if args.day else missing_days(folder, date.today())
    if not days:
        print("nothing to do: yesterday's report exists")
        return 0
    try:
        facts = write_reports(days, args.projects_root, args.gh_user, folder)
    except Exception as exc:
        if args.notify:
            team_log.notify("הדוח היומי נכשל", f"פרטים ביומן {os.path.join(folder, 'run.log')}")
        print(f"{datetime.now(timezone.utc).isoformat(timespec='seconds')} daily report failed: {exc!r}", file=sys.stderr)
        raise
    print(f"{days[-1]}: {headline(facts)}\n{os.path.join(folder, 'latest.html')}")
    if args.notify and worked(facts):
        team_log.notify("דוח יומי על העבודה עם הסוכנים", headline(facts))
    return 0


if __name__ == "__main__":
    sys.exit(main())
