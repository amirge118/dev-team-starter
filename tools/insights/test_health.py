#!/usr/bin/env python3
"""Tests for health.py, live.py and the git merge detection. Run: python3 -I -B tools/insights/test_health.py"""
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import health  # noqa: E402
import insights  # noqa: E402
import live  # noqa: E402

NOW = datetime(2026, 12, 20, 12, tzinfo=timezone.utc)


def at(days):
    return (NOW - timedelta(days=days)).isoformat()


def run(days, type_="backend-developer", project="p", item="T-1", cost=1.0, minutes=5.0, verdict="", calls=10, errors=0,
        model="sonnet-a", rewrites=0, rounds=1):
    return {"rounds": rounds, "verdicts": [verdict] if verdict else [], "_verdict_log": [(at(days), [(verdict, [])])] if verdict else [], "issue_keys": item, "start": at(days), "end": at(days), "type": type_, "project": project, "item": item, "est_cost_usd": cost,
            "active_min": minutes, "tool_calls": calls, "tool_errors": errors, "hook_asks": 0,
            "model_used": model, "slow_step_rewrites": rewrites}


def ask(days, reason, wait=60, outcome="ran", project="p"):
    return {"kind": "hook_ask", "ts": at(days), "reason_code": reason, "wait_s": wait, "outcome": outcome, "project": project}


PUSH = "pushing or opening a PR is not pre-approved for this project"


class Approvals(unittest.TestCase):
    def advice(self, events, settings=None):
        return {a["class"]: a for a in health.approvals(events, NOW - timedelta(days=18), settings or {})}

    def test_only_a_reversible_class_with_enough_yes_answers_can_be_opened(self):
        got = self.advice([ask(1, PUSH)] * 20 + [ask(1, "command reaches the PRODUCTION environment 'x'")] * 300)
        self.assertIn("can be opened: approvals.agents_push_and_open_prs in p", got["push or open a PR"]["advice"])
        self.assertAlmostEqual(got["push or open a PR"]["bound"], 0.15)
        self.assertIn("stays with you", got["production"]["advice"])

    def test_one_rejection_or_too_few_prompts_keeps_asking(self):
        self.assertIn("keep asking", self.advice([ask(1, PUSH)] * 40 + [ask(1, PUSH, outcome="rejected")])["push or open a PR"]["advice"])
        self.assertIn("keep measuring", self.advice([ask(1, PUSH)] * 19)["push or open a PR"]["advice"])

    def test_a_project_that_already_opened_it_does_not_count(self):
        self.assertEqual(self.advice([ask(1, PUSH)] * 30, {"p": {"agents_push_and_open_prs": True}}), {})

    def test_unknown_and_protected_pushes_stay_with_the_user(self):
        got = self.advice([ask(1, "direct push to a protected branch")] * 50 + [ask(1, "something new")] * 50)
        self.assertEqual({a["reversible"] for a in got.values()}, {False})


class Periods(unittest.TestCase):
    def found(self, agents, events=(), sessions=(), reverted=None, settings=None):
        mid, old = NOW - timedelta(days=4), NOW - timedelta(days=18)
        now, prev = (health.period(list(sessions), agents, list(events), a, b) for a, b in ((mid, NOW), (old, mid)))
        looping, stalled = health.items_not_passing(list(sessions), agents, NOW)
        stats = {"handoffs": 0, "complete": None, "exact_waits": 0, "exact_wait_h": 0}
        return " | ".join(what + " > " + do for _, what, do in health.findings(
            now, prev, health.approvals(list(events), old, settings or {}), looping, stalled, stats, reverted or {}, settings or {}))

    def test_a_rise_is_reported_inside_one_project_only(self):
        before = [run(10, item="") for _ in range(5)]
        self.assertIn("p backend-developer: the median round rose in cost ($) from 1.0 to 2.0", self.found(before + [run(1, item="", cost=2.0)] * 5))
        self.assertNotIn("rose", self.found(before + [run(1, item="", cost=2.0, project="other")] * 5))
        self.assertNotIn("rose", self.found(before + [run(1, item="", cost=2.0)] * 4))       # too few runs
        self.assertNotIn("rose", self.found(before + [run(1, item="", cost=1.2)] * 5))

    def test_a_run_with_more_rounds_is_not_a_rise(self):
        before = [run(10, item="") for _ in range(5)]
        self.assertNotIn("rose", self.found(before + [run(1, item="", cost=3.0, minutes=15.0, rounds=3)] * 5))
        self.assertIn("cost ($) from 1.0 to 2.0", self.found(before + [run(1, item="", cost=6.0, minutes=15.0, rounds=3)] * 5))

    def test_a_rise_names_long_steps_and_a_model_change(self):
        old = [run(8) for _ in range(6)]
        found = self.found(old + [run(1, cost=3.0, rewrites=4, model="sonnet-b") for _ in range(6)])
        text = next(f for f in found.split(" | ") if "median round rose" in f)
        self.assertIn("4.0 times per run, 0.0 before", text)
        self.assertIn("from sonnet-a (6) to sonnet-b (6)", text)
        self.assertIn("under 4 minutes", text)
        text = next(f for f in self.found(old + [run(1, cost=3.0) for _ in range(6)]).split(" | ") if "median round rose" in f)
        self.assertNotIn("times per run", text)
        self.assertIn("compare the size", text)

    def test_waits_overlapping_in_time_count_once(self):
        self.assertAlmostEqual(health.union_hours([ask(1, PUSH, 3600), ask(1, PUSH, 3600), ask(2, PUSH, 1800)]), 1.5)
        self.assertIn("Work waited 3.0 h", self.found([], [ask(1, PUSH, 3 * 3600)]))

    def test_looping_and_stalled_items(self):
        reject = [run(1, "qa-engineer", verdict="CHANGES REQUESTED")] * 2
        self.assertIn("rejected 2+ times and are not merged: p T-1", self.found(reject))
        self.assertIn("no merge for 3+ days: p T-1", self.found([run(5)]))
        self.assertNotIn("no merge", self.found([run(1)]))
        merged = [{"project": "p", "_prs_merged": {"T-1": NOW}, "end": at(30), "requests_main": 0, "large_ctx_requests": 0}]
        self.assertEqual(self.found(reject + [run(5)], sessions=merged), "")

    def test_a_revert_asks_to_close_the_merge_approval(self):
        self.assertIn("back to false", self.found([], reverted={"p": 1}, settings={"p": {"lead_merges_to_integration": True}}))
        self.assertNotIn("back to false", self.found([], reverted={"p": 1}, settings={"p": {}}))


class Quality(unittest.TestCase):
    LO = NOW - timedelta(days=7)

    def unapproved(self, agents, merged=1.0, aliases=None, item="T-1"):
        sessions = [{"project": "p", "_prs_merged": {item: NOW - timedelta(days=merged)}}]
        return [(r["item"], r["why"]) for r in health.merged_without_approval(sessions, agents, {"p": aliases or {}}, self.LO, NOW)]

    def test_merged_without_an_approving_review(self):
        build = run(3)
        self.assertEqual(self.unapproved([build]), [("T-1", "no review")])
        self.assertEqual(self.unapproved([build, run(2, "qa-engineer", verdict="APPROVED")]), [])
        self.assertEqual(self.unapproved([build, run(2, "qa-engineer", verdict="CHANGES REQUESTED")]), [("T-1", "qa-engineer rejected it last")])
        self.assertEqual(self.unapproved([build, run(2, "qa-engineer", verdict="CHANGES REQUESTED"), run(1.5, "qa-engineer", verdict="APPROVED")]), [])
        self.assertEqual(self.unapproved([build, run(2, "qa-engineer", verdict="APPROVED"), run(2, "security-reviewer", verdict="CHANGES REQUESTED")]),
                         [("T-1", "security-reviewer rejected it last")])

    def test_only_reviews_before_the_merge_and_only_team_work_count(self):
        self.assertEqual(self.unapproved([run(3), run(0.5, "qa-engineer", verdict="APPROVED")]), [("T-1", "no review")])
        self.assertEqual(self.unapproved([run(3, "product-manager")]), [])
        self.assertEqual(self.unapproved([run(12)], merged=10), [])                # merged before this period

    def test_a_review_of_the_pr_or_of_several_items_counts(self):
        self.assertEqual(self.unapproved([run(3), run(2, "qa-engineer", item="#94", verdict="APPROVED")], aliases={"#94": ["T-1"]}), [])
        self.assertEqual(self.unapproved([run(3), run(2, "qa-engineer", item="T-7 T-1", verdict="APPROVED")]), [])

    def test_one_report_about_two_items_counts_for_each_by_its_own_line(self):
        review = {**run(2, "qa-engineer", item="T-2 T-1", verdict="CHANGES REQUESTED"),
                  "_verdict_log": [(at(2), [("CHANGES REQUESTED", ["T-2"]), ("APPROVED", ["T-1"])])]}
        self.assertEqual(self.unapproved([run(3), review]), [])
        self.assertEqual(self.unapproved([run(3, item="T-2"), review], item="T-2"), [("T-2", "qa-engineer rejected it last")])

    def test_items_merged_in_one_pr_share_their_reviews(self):
        reviews = [run(2.5, "qa-engineer", verdict="CHANGES REQUESTED"), run(2, "qa-engineer", item="T-9", verdict="APPROVED")]
        self.assertEqual(self.unapproved([run(3), *reviews], aliases={"#106": ["T-1", "T-9"]}), [])
        self.assertEqual(self.unapproved([run(3), *reviews]), [("T-1", "qa-engineer rejected it last")])

    def test_a_security_review_does_not_replace_qa(self):
        self.assertEqual(self.unapproved([run(3), run(2, "security-reviewer", verdict="APPROVED")]), [("T-1", "no QA review")])

    def test_a_review_without_a_readable_verdict_is_reported_as_such(self):
        self.assertEqual(self.unapproved([run(3), run(2, "qa-engineer")]), [("T-1", "review without a verdict")])

    def test_causes_and_merges_become_findings(self):
        events = [{"ts": at(1), "causes": {"stale-docs": 3, "weak-test": 1}}, {"ts": at(1), "causes": {"stale-docs": 1}}, {"ts": at(9), "causes": {"design": 9}}]
        causes = health.cause_counts(events, self.LO, NOW)
        self.assertEqual(causes, {"stale-docs": 4, "weak-test": 1})
        prs = [{"project": "p", "number": n, "ci": c, "repairs": []} for n, c in ((1, "not started"), (2, "not started"), (3, "green"), (4, "red"))]
        text = " | ".join(f"{s}: {w} > {d}" for s, w, d in health.quality_findings(causes, [{"project": "p", "item": "T-1", "why": "no review"}], prs))
        self.assertIn("high: p: 2 of 4 merged PRs had CI that never started", text)
        self.assertIn("high: p: 1 of 4 merged PRs had red CI", text)
        self.assertIn("p T-1 (no review)", text)
        self.assertIn("4 of 5 causes of rejection were `stale-docs`", text)
        self.assertEqual(health.quality_findings({"stale-docs": 2}, [], [prs[2]]), [])


class Git(unittest.TestCase):
    def test_items_merged_without_gh(self):
        with tempfile.TemporaryDirectory() as d:
            def git(*a):
                subprocess.run(["git", "-C", d, "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", *a],
                               check=True, capture_output=True)
            os.makedirs(os.path.join(d, ".claude"))
            os.makedirs(os.path.join(d, "docs"))
            with open(os.path.join(d, ".claude", "dev-team.json"), "w", encoding="utf-8") as fh:
                json.dump({"branches": {"integration": "dev"}}, fh)
            with open(os.path.join(d, "docs", "BACKLOG.md"), "w", encoding="utf-8") as fh:
                fh.write("| V2-4 (GH-44) | store |\n")
            git("init", "-q", "-b", "dev")
            for subject in ("feat: x (T-1)", "docs(backlog): plan T-2 and T-3", "docs(T-4): guide", "feat(T-5a): half", "GH-44 feat: store",
                            'Revert "feat: x (T-1)"'):
                git("commit", "-q", "--allow-empty", "-m", subject)
            git("switch", "-q", "-c", "feat/T-9")
            git("commit", "-q", "--allow-empty", "-m", "feat: not merged (T-9)")
            since = datetime.now(timezone.utc) - timedelta(days=1)
            self.assertEqual(sorted(insights.git_merged_items(d, since)), ["GH-44", "T-1", "T-4", "T-5", "V2-4"])
            git("switch", "-q", "dev")
            git("commit", "-q", "--allow-empty", "-m", "feat(T-78): no codex (#94)")
            git("commit", "-q", "--allow-empty", "-m", "chore: T-80 and T-81 (#95)")
            self.assertEqual(insights.item_aliases(d, since), {"#94": ["T-78"], "#95": ["T-80", "T-81"], "GH-44": ["V2-4"]})
            self.assertEqual(health.reverts([d], since), {os.path.basename(d): 1})
        self.assertEqual(insights.git_merged_items("/nonexistent", since), {})


class Live(unittest.TestCase):
    def test_states_of_running_agents(self):
        now = NOW.timestamp()
        start = lambda aid, mins, s="s1": {"event": "agent_start", "agent_id": aid, "agent": "qa-engineer", "session": s, "transcript": "",  # noqa: E731
                                           "ts": datetime.fromtimestamp(now - mins * 60, timezone.utc).isoformat()}
        events = [start("a", 5), start("b", 30), start("c", 300), start("d", 40), start("e", 5), start("f", 5, "s2"),
                  {"event": "agent_stop", "agent_id": "e", "session": "s1"}, {"event": "session_end", "agent_id": "", "session": "s2"}]
        got = {a["agent_id"]: a["state"] for a in live.running_agents(events, [{"agent_id": "d", "asked": now - 600}], now)}
        self.assertEqual(got, {"a": "working", "b": "quiet", "c": "gone", "d": "waiting"})

    def test_item_name_cannot_leave_the_folder(self):
        self.assertIn("no stored handoffs", live.item_view("/tmp/none", "../../etc"))


class Report(unittest.TestCase):
    def test_empty_run_prints_a_report(self):
        with tempfile.TemporaryDirectory() as d:
            os.environ["DEV_TEAM_INSIGHTS_DIR"] = d
            self.addCleanup(os.environ.pop, "DEV_TEAM_INSIGHTS_DIR")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(health.main(["--projects-root", os.path.join(d, "none")]), 0)
            self.assertIn("Nothing crossed a threshold.", out.getvalue())
            self.assertTrue(os.listdir(os.path.join(d, "health")))


if __name__ == "__main__":
    unittest.main(verbosity=1)
