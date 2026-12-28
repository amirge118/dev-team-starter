#!/usr/bin/env python3
"""Tests for daily.py. Run: python3 -I -B tools/insights/test_daily.py"""
import contextlib
import io
import os
import re
import sys
import tempfile
import unittest
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import daily  # noqa: E402
import insights  # noqa: E402

LO = datetime(2026, 12, 20, tzinfo=timezone.utc)
HI = LO + timedelta(days=1)
RATES = {"m": {"per_unit": 0.001}}
OK, NO = "APPROVED", "CHANGES REQUESTED"


def at(hours):
    return LO + timedelta(hours=hours)


def use(hours, tokens):
    return (at(hours), "m", Counter(input=tokens))


def agent(type_="backend-developer", item="T-1", start=1, usage=(), verdicts=(), project="p", what="build it", cost=1.0):
    return {"project": project, "type": type_, "item": item, "issue_keys": item, "start": at(start).isoformat(), "end": at(start + 1).isoformat(),
            "description": what, "_usage": list(usage), "est_cost_usd": cost, "rounds": max(len(verdicts), 1), "session": "s",
            "verdicts": [v for _, v in verdicts], "_verdict_log": [(at(h).isoformat(), [(v, [])]) for h, v in verdicts]}


def session(usage=(), merged=None, project="p"):
    return {"project": project, "session": "abc", "_usage": list(usage), "_prs_merged": {k: at(h) for k, h in (merged or {}).items()}}


def facts(sessions=(), agents=(), log=(), prs=(), pending=(), aliases=None):
    return daily.day_facts(list(sessions), list(agents), list(log), aliases or {}, list(prs), list(pending), RATES, LO, HI)


class Text(HTMLParser):
    """The text of every block element, as the reader sees it."""
    def __init__(self, page):
        super().__init__()
        self.blocks, self.open = [], 0
        self.feed(page)

    def handle_starttag(self, tag, attrs):
        if tag in ("h1", "h2", "p", "li", "td", "th"):
            self.blocks.append("")
            self.open += 1

    def handle_endtag(self, tag):
        if tag in ("h1", "h2", "p", "li", "td", "th"):
            self.open -= 1

    def handle_data(self, data):
        if self.open:
            self.blocks[-1] += data


class Facts(unittest.TestCase):
    def test_only_the_cost_of_that_day_counts_and_the_lead_is_included(self):
        f = facts([session([use(-5, 9000), use(2, 4000)])], [agent(start=-30, usage=[use(-30, 7000), use(3, 1000), use(30, 500)])])
        self.assertEqual((f["cost"], f["lead_cost"], f["runs"]), (5.0, 4.0, 1))
        self.assertEqual([(s["who"], s["cost"]) for s in f["spenders"]], [("lead", 4.0), ("backend-developer", 1.0)])

    def test_a_model_without_a_price_makes_the_cost_a_lower_bound(self):
        f = facts([session([(at(1), "new", Counter(input=5)), use(1, 1000)])])
        self.assertEqual((f["cost"], f["cost_partial"]), (1.0, True))

    def test_a_run_is_compared_with_the_earlier_runs_of_its_type(self):
        old = [agent(start=-24 * d, cost=1.0) for d in range(1, 6)]
        f = facts([], old + [agent(usage=[use(1, 4000)])])
        self.assertEqual(f["spenders"][0]["times"], 4.0)
        self.assertIsNone(facts([], old[:4] + [agent(usage=[use(1, 4000)])])["spenders"][0]["times"])      # too few to compare

    def test_first_review_belongs_to_the_day_it_happened(self):
        f = facts([], [agent("qa-engineer", "T-1", -20, verdicts=[(-19, NO), (2, OK)]),                   # first review was yesterday
                       agent("qa-engineer", "T-2", 1, verdicts=[(2, OK)]), agent("security-reviewer", "T-2", 1, verdicts=[(3, NO)]),
                       agent("qa-engineer", "T-3", 1, verdicts=[(2, OK)])])
        self.assertEqual((f["first_passed"], f["first_failed"]), ([("p", "T-3")], [("p", "T-2")]))
        self.assertEqual(f["review_rounds"], {("p", "T-1"): 1, ("p", "T-2"): 2, ("p", "T-3"): 1})

    def test_handoffs_waits_and_merges_of_the_day(self):
        log = [{"event": "handoff_returned", "ts": at(1).isoformat()}, {"event": "agent_stop", "ts": at(1).isoformat(), "complete": True},
               {"event": "agent_stop", "ts": at(1).isoformat(), "complete": False}, {"event": "agent_stop", "ts": at(30).isoformat(), "complete": False},
               {"event": "answered", "ts": at(2).isoformat(), "wait_s": 1200}, {"event": "answered", "ts": at(2).isoformat(), "wait_s": 5}]
        prs = [{"project": "p", "number": 5, "merged": at(2), "ci": "not started", "repairs": []}, {"project": "p", "number": 6, "merged": at(40), "ci": "red", "repairs": []}]
        f = facts([session(merged={"T-1": 3, "T-9": 30})], log=log, prs=prs)
        self.assertEqual((f["returned"], f["handoffs"], f["incomplete"]), (1, 2, 1))
        self.assertEqual((f["waits"], f["long_waits"], f["longest_wait_min"]), (2, 1, 20))
        self.assertEqual((f["merged"], [p["number"] for p in f["prs"]]), ([("p", "T-1")], [5]))


class Page(unittest.TestCase):
    BUSY = dict(sessions=[session([use(2, 4000)], {"T-1": 9})],
                agents=[agent(start=1, usage=[use(1, 9000)], what="<script>alert(1)</script>"), agent("qa-engineer", "T-1", 2, verdicts=[(3, NO), (4, NO), (5, NO)]),
                        agent("qa-engineer", "T-2", 2, verdicts=[(3, OK)])],
                log=[{"event": "agent_stop", "ts": at(3).isoformat(), "complete": True, "causes": {"stale-docs": 2, "weak-test": 1}},
                     {"event": "answered", "ts": at(2).isoformat(), "wait_s": 1200}],
                prs=[{"project": "p", "number": 5, "merged": at(2), "ci": "not started", "repairs": [3]}],
                pending=[{"agent": "qa-engineer", "asked": HI.timestamp() - 7200, "category": "git push", "project": "p"}])

    def page(self, **kw):
        return daily.render(facts(**kw), date(2026, 12, 20), github=True)

    def test_every_line_starts_with_a_hebrew_word_and_has_no_invisible_marks(self):
        page = self.page(**self.BUSY)
        for block in Text(page).blocks:
            self.assertRegex(block.strip(), r"^[\u05d0-\u05ea]", block)
        self.assertNotRegex(page, "[\u200e\u200f\u202a-\u202e\u2066-\u2069]")
        self.assertIn('dir="rtl"', page)

    def test_text_from_transcripts_is_escaped(self):
        page = self.page(**self.BUSY)
        self.assertNotIn("<script", page)
        self.assertIn("&lt;script&gt;", page)

    def test_problems_come_first_and_reach_the_headline(self):
        page, f = self.page(**self.BUSY), facts(**self.BUSY)
        text = "\n".join(Text(page).blocks)
        for want in ("T-1", "בלי שה־CI התחיל", "3 סבבי ביקורת", "מסמכים לא מעודכנים: 2", "ממתינה"):
            self.assertIn(want, text)
        self.assertLess(page.index("<h2>דורש תשומת לב"), page.index("<h2>עלות"))
        self.assertIn(f"{len(daily.attention(f))} דברים", daily.headline(f))

    def test_the_item_key_is_not_repeated_and_long_waits_are_in_hours(self):
        self.assertEqual(daily.task({"project": "p", "item": "T-1", "what": "T-1 page"}), "משימה <bdi>p T-1 page</bdi>")
        self.assertEqual(daily.task({"project": "p", "item": "T-1", "what": "page"}), "משימה <bdi>p T-1 page</bdi>")
        self.assertEqual(daily.task({"project": "p", "item": "", "what": ""}), "סשן שלם ב־<bdi>p</bdi>")
        self.assertEqual((daily.duration(20), daily.duration(656)), ("20 דקות", "10.9 שעות"))

    def test_a_day_without_work(self):
        self.assertIn("לא הייתה עבודה", self.page())
        self.assertIn("לא הייתה עבודה", daily.headline(facts()))

    def test_every_cause_has_a_hebrew_name(self):
        self.assertEqual(set(daily.CAUSES), set(insights.CAUSES))


class Schedule(unittest.TestCase):
    def test_missed_days_are_filled_up_to_a_week(self):
        today = date(2026, 12, 20)
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(daily.missing_days(d, today), [date(2026, 12, 19)])
            for name in ("2026-12-16.html", "latest.html", "run.log"):
                open(os.path.join(d, name), "w").close()
            self.assertEqual(daily.missing_days(d, today), [date(2026, 12, n) for n in (17, 18, 19)])
            open(os.path.join(d, "2026-12-19.html"), "w").close()
            self.assertEqual(daily.missing_days(d, today), [])
            os.remove(os.path.join(d, "2026-12-19.html"))
            os.rename(os.path.join(d, "2026-12-16.html"), os.path.join(d, "2026-11-01.html"))
            self.assertEqual(len(daily.missing_days(d, today)), 7)

    def test_a_local_day_can_have_25_hours(self):
        os.environ["TZ"] = "Asia/Jerusalem"
        daily.time.tzset()
        self.addCleanup(daily.time.tzset)
        self.addCleanup(os.environ.pop, "TZ")
        lo, hi = daily.day_bounds(date(2026, 10, 25))
        self.assertEqual((hi - lo).total_seconds() / 3600, 25)

    def test_the_job_runs_daily_and_at_login(self):
        job = daily.launch_agent("08:05", "someone", "/data")
        self.assertEqual((job["StartCalendarInterval"], job["RunAtLoad"]), ({"Hour": 8, "Minute": 5}, True))
        self.assertEqual(job["ProgramArguments"][-3:], ["--notify", "--gh-user", "someone"])
        self.assertNotIn("Cellar", job["ProgramArguments"][0])             # a versioned path breaks with the next upgrade
        self.assertNotIn("TOKEN", str(job))
        self.assertNotIn("ProcessType", job)                               # "Background" lets macOS hold the job back
        with self.assertRaises(ValueError):
            daily.launch_agent("25:00", "", "/data")

    def test_a_run_writes_private_files_and_a_second_run_does_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            os.environ["DEV_TEAM_INSIGHTS_DIR"] = d
            self.addCleanup(os.environ.pop, "DEV_TEAM_INSIGHTS_DIR")
            for want in ("latest.html", "nothing to do"):
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    self.assertEqual(daily.main(["--projects-root", os.path.join(d, "none")]), 0)
                self.assertIn(want, out.getvalue())
            names = sorted(os.listdir(os.path.join(d, "daily")))
            self.assertEqual((len(names), names[-1]), (2, "latest.html"))
            self.assertTrue(re.match(r"\d{4}-\d\d-\d\d\.html", names[0]))
            self.assertEqual(os.stat(os.path.join(d, "daily", names[0])).st_mode & 0o777, 0o600)


if __name__ == "__main__":
    unittest.main(verbosity=1)
