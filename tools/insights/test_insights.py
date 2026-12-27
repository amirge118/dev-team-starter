#!/usr/bin/env python3
"""Tests for tools/insights/insights.py on synthetic transcripts.

Run: python3 -I -B tools/insights/test_insights.py
"""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import insights  # noqa: E402

FAKE_SECRET = "sk-TESTSECRETabcdefghijklmnop"
PROJECT = "/tmp/fake-root/demo-proj"


def ts(sec):
    return f"2026-12-01T10:{sec // 60:02d}:{sec % 60:02d}.000Z"


def assistant(sec, mid, content, model="claude-opus-5-5", usage=None):
    return {"type": "assistant", "timestamp": ts(sec), "permissionMode": "auto",
            "message": {"id": mid, "model": model, "content": content,
                        "usage": usage or {"input_tokens": 10, "output_tokens": 100, "cache_read_input_tokens": 1000,
                                           "cache_creation_input_tokens": 0}}}


def tool_use(tid, name, inp):
    return {"type": "tool_use", "id": tid, "name": name, "input": inp}


def result(sec, tid, text="ok", is_error=False):
    return {"type": "user", "timestamp": ts(sec),
            "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": tid, "content": text, "is_error": is_error}]}}


def hook(sec, tid, decision, reason):
    out = {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": decision, "permissionDecisionReason": reason}}
    return {"type": "attachment", "timestamp": ts(sec),
            "attachment": {"type": "hook_success", "hookEvent": "PreToolUse", "toolUseID": tid, "stdout": json.dumps(out)}}


PLUGIN_PR_REASON = ("[dev-team-starter] pushing or opening a PR is not pre-approved for this project "
                    "(approvals.agents_push_and_open_prs). Needs the user's yes.")
DESTRUCTIVE_REASON = "Destructive command (rm -rf / git reset --hard). Check the exact target before approving."

MAIN = [
    assistant(0, "m1", [tool_use("t1", "Bash", {"command": f"rm -rf /tmp/scratch && echo {FAKE_SECRET} me@example.com"})]),
    hook(1, "t1", "ask", DESTRUCTIVE_REASON),
    # rtk-style rewrite: not friction
    {"type": "attachment", "timestamp": ts(1), "attachment": {"type": "hook_success", "hookEvent": "PreToolUse", "toolUseID": "t1",
                                                              "stdout": json.dumps({"hookSpecificOutput": {"updatedInput": {"command": "x"}}})}},
    result(61, "t1"),
    # same message id streamed twice: usage counted once
    assistant(62, "m2", [tool_use("t2", "Bash", {"command": "gh pr create --title x"})]),
    assistant(62, "m2", [{"type": "text", "text": "opening PR"}]),
    hook(63, "t2", "ask", PLUGIN_PR_REASON),
    result(90, "t2", "The user doesn't want to proceed with this tool use. The tool use was rejected.", True),
    assistant(91, "m3", [tool_use("t3", "Agent", {"subagent_type": "dev-team-starter:qa-engineer", "description": "Review PR #12 (GH-5)", "prompt": "..."}),
                         tool_use("t4", "Agent", {"subagent_type": "dev-team-starter:security-reviewer", "model": "opus",
                                                  "description": "Security review PR 12, trigger: webhook input", "prompt": "..."})]),
    result(300, "t3", "done"),
    result(310, "t4", "done"),
    assistant(311, "m4", [tool_use("t5", "Bash", {"command": "rm -rf ~"})]),
    result(312, "t5", "Permission for this command was denied by a built-in Claude Code safety check, not by the user.", True),
    {"type": "attachment", "timestamp": ts(313), "attachment": {"type": "agent_ask_notice", "lines": ["Agent abc123 is waiting for permission to use Bash."]}},
    {"type": "attachment", "timestamp": ts(314), "attachment": {"type": "agent_ask_notice", "lines": ["Agent abc123 is waiting for permission to use Bash."]}},
    assistant(320, "m5", [tool_use("t6", "AskUserQuestion", {"questions": [{"header": "Commit", "question": "q?"}]})]),
    result(380, "t6", "answered"),
    assistant(381, "m6", [tool_use("t7", "Skill", {"skill": "dev-team-starter:team-lead"})]),
    assistant(382, "m7", [tool_use("t8", "Bash", {"command": "gh pr create --base main --head fix/GH-5-y --title \"GH-5 fix(x): y\" --body-file -"})]),
    result(383, "t8", "https://github.com/o/r/pull/12"),
    assistant(384, "m8", [tool_use("t9", "Bash", {"command": "gh pr merge 12 --squash --delete-branch"})]),
    result(385, "t9", "merged"),
    {"type": "cost-state", "sessionId": "s1", "totalCostUSD": 2.0, "totalAPIDuration": 60000, "modelUsage": {}},
    # opus: 8 unique main messages x (10 in, 100 out, 1000 cache read) = 4480 weighted units at $1e-3
    # sonnet: 3 agent messages x the same = 1680 units at $5e-4
    {"type": "cost-state", "sessionId": "s1", "totalCostUSD": 5.32, "totalAPIDuration": 120000,
     "modelUsage": {"claude-opus-5-5": {"inputTokens": 80, "outputTokens": 800, "cacheReadInputTokens": 8000, "costUSD": 4.48},
                    "claude-sonnet-5-5": {"inputTokens": 30, "outputTokens": 300, "cacheReadInputTokens": 3000, "costUSD": 0.84}}},
    {"type": "system", "subtype": "api_error", "timestamp": ts(390)},
]

QA_AGENT = [
    assistant(100, "q1", [{"type": "text", "text": "Looking"}], model="claude-sonnet-5-5"),
    assistant(200, "q2", [{"type": "text", "text": "VERDICT: CHANGES REQUESTED\nfindings..."}], model="claude-sonnet-5-5"),
]
QA_META = {"agentType": "dev-team-starter:qa-engineer", "toolUseId": "t3", "description": "Review PR #12 (GH-5)",
           "model": "claude-sonnet-5-5", "finished": True, "requestShape": "background", "worktreePath": "/x"}
SEC_AGENT = [assistant(150, "s1", [{"type": "text", "text": "VERDICT: APPROVED"}], model="claude-sonnet-5-5")]
SEC_META = {"agentType": "dev-team-starter:security-reviewer", "toolUseId": "t4",
            "description": "Security review PR 12, trigger: webhook input", "model": "claude-sonnet-5-5", "finished": True}


def write_jsonl(path, records):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        for r in records:
            fh.write(json.dumps(r) + "\n")
        fh.write("not json\n")


class Fixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = os.path.join(self.tmp.name, "projects")
        enc = insights.encode_project_path(PROJECT)
        d = os.path.join(self.root, enc)
        write_jsonl(os.path.join(d, "s1.jsonl"), MAIN)
        write_jsonl(os.path.join(d, "s1", "subagents", "agent-qa1.jsonl"), QA_AGENT)
        with open(os.path.join(d, "s1", "subagents", "agent-qa1.meta.json"), "w") as fh:
            json.dump(QA_META, fh)
        write_jsonl(os.path.join(d, "s1", "subagents", "agent-sec1.jsonl"), SEC_AGENT)
        with open(os.path.join(d, "s1", "subagents", "agent-sec1.meta.json"), "w") as fh:
            json.dump(SEC_META, fh)
        # a worktree dir of the same project (included) and a similarly named project (excluded)
        write_jsonl(os.path.join(self.root, enc + "--claude-worktrees-agent-x", "s2.jsonl"), [assistant(0, "w1", [])])
        write_jsonl(os.path.join(self.root, enc + "2", "s3.jsonl"), [assistant(0, "z1", [])])
        self.sessions, self.agents, self.events, self.missing, self.rates = insights.collect([PROJECT], self.root)
        self.s1 = next(s for s in self.sessions if s["session"] == "s1")

    def tearDown(self):
        self.tmp.cleanup()


def handback(tid, message):
    return tool_use(tid, "SubagentHandback", {"message": message})


def delivered(sec, tid, ok=True):
    note = "Report delivered to your caller." if ok else "Your report wasn't delivered because a SubagentStop hook blocked it."
    return result(sec, tid, [{"type": "text", "text": json.dumps({"success": ok, "message": note}, separators=(",", ":"))}])


def coordinator(sec, text="Re-review the fixes"):
    return {"type": "user", "timestamp": ts(sec), "message": {"role": "user", "content": f"The coordinator sent a message while you were working:\n{text}"}}


class RoundTests(unittest.TestCase):
    """An agent that is resumed reports more than once in one transcript."""

    def rounds(self, records):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "agent-x.jsonl")
            write_jsonl(path, records)
            a = insights.analyze_file(path, "p", "s", "qa-engineer", "x")
        return a["rounds"], a["verdicts"]

    def text(self, sec, mid, text):
        return assistant(sec, mid, [{"type": "text", "text": text}])

    def test_reports_through_the_handback_tool(self):
        got = self.rounds([assistant(1, "a", [handback("h1", "VERDICT: CHANGES REQUESTED\n1 major")]), delivered(2, "h1"),
                           self.text(3, "b", "Report sent."), coordinator(60),
                           assistant(70, "c", [handback("h2", "VERDICT: APPROVED")]), delivered(71, "h2")])
        self.assertEqual(got, (2, ["CHANGES REQUESTED", "APPROVED"]))

    def test_a_blocked_handback_is_not_a_round(self):
        got = self.rounds([assistant(1, "a", [handback("h1", "VERDICT: CHANGES REQUESTED")]), delivered(2, "h1", ok=False),
                           assistant(3, "b", [handback("h2", "VERDICT: CHANGES REQUESTED\n```handoff```")]), delivered(4, "h2")])
        self.assertEqual(got, (1, ["CHANGES REQUESTED"]))

    def test_reports_as_text(self):
        got = self.rounds([self.text(1, "a", "VERDICT: CHANGES REQUESTED"), coordinator(60), self.text(61, "b", "Looking"),
                           self.text(90, "c", "VERDICT: APPROVED")])
        self.assertEqual(got, (2, ["CHANGES REQUESTED", "APPROVED"]))

    def test_a_closing_remark_does_not_replace_the_verdict(self):
        got = self.rounds([self.text(1, "a", "VERDICT: APPROVED (T-1 fixes)"), self.text(9, "b", "The verdict above stands: **APPROVED**.")])
        self.assertEqual(got, (1, ["APPROVED"]))

    def test_verdict_lines_name_their_items(self):
        text = "VERDICT: CHANGES REQUESTED (T-25, feat/T-25-x)\n**VERDICT: APPROVED** (PR #13)\nEarlier I wrote VERDICT: BLOCKED."
        self.assertEqual(insights.verdict_lines(text), [("CHANGES REQUESTED", ["T-25"]), ("APPROVED", ["#13"])])
        self.assertEqual(insights.verdict_lines("All good. VERDICT: APPROVED"), [("APPROVED", [])])
        self.assertEqual(insights.verdict_lines("no verdict yet"), [])

    def test_a_message_in_the_middle_of_work_does_not_end_the_round(self):
        got = self.rounds([self.text(1, "a", "Looking"), assistant(2, "b", [tool_use("t", "Bash", {"command": "ls"})]), result(3, "t"),
                           coordinator(4, "also check X"), self.text(5, "c", "VERDICT: APPROVED")])
        self.assertEqual(got, (1, ["APPROVED"]))

    def test_an_item_counts_every_round_of_its_reviewers(self):
        row = {"project": "p", "item": "T-1", "start": "1", "type": "qa-engineer", "est_cost_usd": 1.0, "rounds": 2,
               "verdicts": ["CHANGES REQUESTED", "APPROVED"]}
        item, = insights.item_rows([], [row])
        self.assertEqual(item["first_verdicts"], {"qa-engineer": "CHANGES REQUESTED"})
        self.assertEqual((item["verdicts"], item["review_runs"], item["runs"]), (["CHANGES REQUESTED", "APPROVED"], 2, 1))


class HelperTests(unittest.TestCase):
    def test_encoding_matches_claude_code_layout(self):
        self.assertEqual(insights.encode_project_path("/Users/a/Dev/Her"), "-Users-a-Dev-Her")
        self.assertEqual(insights.encode_project_path("/Users/a/.claude/x_y"), "-Users-a--claude-x-y")

    def test_redaction_masks_secrets_emails_and_long_tokens(self):
        out = insights.redact(f"curl -H 'Authorization: Bearer abc.def' {FAKE_SECRET} me@example.com token=xyz {'A' * 45}")
        for leaked in ("abc.def", "TESTSECRET", "me@example.com", "xyz", "A" * 45):
            self.assertNotIn(leaked, out)
        self.assertIn("sk-***", out)

    def test_redaction_keeps_paths_but_masks_named_and_url_credentials(self):
        path = "/Users/a/Dev/Her/.claude/worktrees/agent-a8b736fe577587fc4/tests/test_long_name.py"
        self.assertIn(path, insights.redact(f"cat {path}", 300))
        out = insights.redact("AWS_SECRET_ACCESS_KEY=wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY "
                              "git clone https://user:hunter2@example.org/r.git", 300)
        for leaked in ("wJalrXUtnFEMI", "hunter2"):
            self.assertNotIn(leaked, out)
        self.assertEqual(insights.command_category("Bash", {"command": "cd /x/y && npm test"}), "other:npm")

    def test_command_categories(self):
        cat = insights.command_category
        self.assertEqual(cat("Bash", {"command": "rm -rf /tmp/a /private/tmp/b"}), "rm -r of temp dirs")
        self.assertEqual(cat("Bash", {"command": "rm -rf /tmp/a ./build"}), "rm -r (non-temp)")
        self.assertEqual(cat("Bash", {"command": "gh pr review 7 --comment --body x"}), "gh pr review/comment")
        self.assertEqual(cat("Bash", {"command": "rtk proxy git commit -q -m x"}), "git commit")
        self.assertEqual(cat("Bash", {"command": "git push origin --delete feat/x"}), "git push --delete")
        self.assertEqual(cat("Edit", {"file_path": "a"}), "tool:Edit")
        self.assertEqual(cat("Bash", {"command": "make build"}), "other:make")
        self.assertEqual(cat("Bash", {"command": "MSG='a private\nnote' run"}), "other:run")
        self.assertEqual(cat("Bash", {"command": "'quoted text' x"}), "other")


class CollectTests(Fixture):
    def test_finds_worktree_dirs_but_not_similar_names(self):
        self.assertEqual(sorted(s["session"] for s in self.sessions), ["s1", "s2"])
        self.assertEqual(self.missing, [])

    def test_hook_asks_have_source_reason_outcome_and_wait(self):
        asks = {e["category"]: e for e in self.events if e["kind"] == "hook_ask"}
        self.assertEqual(len(asks), 2)
        tmp = asks["rm -r of temp dirs"]
        self.assertEqual((tmp["source"], tmp["outcome"], tmp["wait_s"]), ("global-destructive-guard", "ran", 61.0))
        pr = asks["gh pr create"]
        self.assertEqual((pr["source"], pr["outcome"]), ("plugin-guard", "rejected"))
        self.assertEqual(pr["reason_code"], "pushing or opening a PR is not pre-approved for this project")
        self.assertEqual((self.s1["asks_plugin"], self.s1["asks_global_guard"]), (1, 1))

    def test_rejection_after_hook_is_not_double_counted(self):
        self.assertEqual(self.s1["user_rejected"], 0)

    def test_other_friction_kinds(self):
        self.assertEqual(self.s1["builtin_denied"], 1)
        self.assertEqual(self.s1["agents_waiting_permission"], 1)  # two notices, one agent
        self.assertEqual(self.s1["ask_user_questions"], 1)
        self.assertEqual(self.s1["api_errors"], 1)
        q = next(e for e in self.events if e["kind"] == "ask_user")
        self.assertEqual((q["reason_code"], q["wait_s"]), ("Commit", 60.0))

    def test_cost_is_max_cost_state_and_tokens_deduped(self):
        self.assertEqual((self.s1["cost_usd"], self.s1["cost_source"]), (5.32, "cost-state"))
        self.assertTrue(self.s1["uses_plugin"])
        self.assertEqual(self.s1["plugin_skills"], "team-lead")
        main = insights.analyze_file(os.path.join(self.root, insights.encode_project_path(PROJECT), "s1.jsonl"), "p", "s1", "main")
        self.assertEqual(main["tokens"]["claude-opus-5-5"]["output"], 800)  # 8 unique message ids x 100

    def test_cache_rewrites_after_idle_are_counted_with_their_trigger(self):
        def at(hhmm):
            return f"2026-12-01T{hhmm}:00.000Z"

        def req(hhmm, mid, read, write):
            return {"type": "assistant", "timestamp": at(hhmm),
                    "message": {"id": mid, "model": "claude-opus-5-5", "content": [{"type": "text", "text": "x"}],
                                "usage": {"input_tokens": 5, "output_tokens": 50, "cache_read_input_tokens": read,
                                          "cache_creation_input_tokens": write,
                                          "cache_creation": {"ephemeral_1h_input_tokens": write}}}}
        recs = [
            req("10:00", "a", 0, 60000),                       # session start: a write, not a rewrite
            req("10:01", "b", 60000, 2000),
            {"type": "user", "timestamp": at("11:40"), "message": {"role": "user", "content": "I am back"}},
            req("11:40", "c", 0, 62000),                       # cache expired: whole context re-written
            {"type": "user", "timestamp": at("13:00"),
             "message": {"role": "user", "content": "<task-notification>agent done</task-notification>"}},
            req("13:00", "d", 0, 63000),
            req("13:01", "e", 63000, 500),
        ]
        path = os.path.join(self.tmp.name, "idle.jsonl")
        with open(path, "w") as f:
            f.write("\n".join(json.dumps(r) for r in recs))
        a = insights.analyze_file(path, "demo", "idle", "main")
        rw = a["cache_rewrites"]
        self.assertEqual([r["after"] for r in rw], ["user", "agent_finished"])
        self.assertEqual([r["tokens"] for r in rw], [62000, 63000])
        self.assertEqual([round(r["idle_s"] / 60) for r in rw], [99, 80])
        self.assertIn("M12_lead_cache_rewrite_share", insights.checkpoint_metrics([], [], []))

    def test_effort_is_read_from_request_blobs(self):
        recs = [{"type": "api-request-blob", "timestamp": ts(0), "message": {"output_config": {"effort": "high"}}},
                assistant(1, "e1", [{"type": "text", "text": "x"}]),
                {"type": "api-request-blob", "timestamp": ts(2), "message": {"output_config": {"effort": "high"}}},
                {"type": "api-request-blob", "timestamp": ts(3), "message": {"output_config": {"effort": "low"}}}]
        path = os.path.join(self.tmp.name, "effort.jsonl")
        with open(path, "w") as f:
            f.write("\n".join(json.dumps(r) for r in recs))
        a = insights.analyze_file(path, "demo", "eff", "main")
        self.assertEqual(insights.main_effort(a["efforts"]), "high")

    def test_parallelism_counts_overlapping_agent_runs(self):
        def run(start, end):
            return {"session": "s", "start": f"2026-12-01T{start}:00+00:00", "end": f"2026-12-01T{end}:00+00:00"}
        p = insights.parallelism([run("10:00", "10:30"), run("10:10", "10:20"), run("10:15", "10:40"), run("11:00", "11:10")])
        self.assertEqual(p["s"]["max_parallel"], 3)
        # agent-minutes: 30 + 10 + 25 + 10 = 75; minutes with 2+ running: 10:10-10:30 (20 min) counted per agent:
        # 10:10-10:15 two agents (10), 10:15-10:20 three (15), 10:20-10:30 two (20) -> 45 of 75
        self.assertAlmostEqual(p["s"]["parallel_share"], 45 / 75, places=3)

    def test_first_pass_approval_share(self):
        ok, no = "APPROVED", "CHANGES REQUESTED"
        items = [{"first_verdicts": {"qa-engineer": ok}}, {"first_verdicts": {"qa-engineer": no}}, {"first_verdicts": {}},
                 {"first_verdicts": {"security-reviewer": ok, "qa-engineer": no}},      # one reviewer's yes does not hide the other's no
                 {"first_verdicts": {"security-reviewer": ok, "qa-engineer": ok}}]
        self.assertAlmostEqual(insights.first_pass_share(items), 2 / 4, places=3)

    def test_github_quality_from_prs_and_ci(self):
        prs = [
            {"number": 1, "title": "feat(api): add export", "mergedAt": "2026-12-10T10:00:00Z", "files": [{"path": "api/x.py"}]},
            {"number": 2, "title": "fix(api): export crash", "mergedAt": "2026-12-12T10:00:00Z", "files": [{"path": "api/x.py"}]},
            {"number": 3, "title": "feat(ui): page", "mergedAt": "2026-12-10T11:00:00Z", "files": [{"path": "ui/p.tsx"}]},
            {"number": 4, "title": 'Revert "feat(ui): page"', "mergedAt": "2026-12-11T09:00:00Z", "files": [{"path": "ui/p.tsx"}]},
            {"number": 5, "title": "docs: readme", "mergedAt": "2026-12-11T12:00:00Z", "files": [{"path": "README.md"}]},
        ]
        runs = [{"conclusion": "success", "createdAt": "2026-12-11T00:00:00Z"},
                {"conclusion": "failure", "createdAt": "2026-12-11T01:00:00Z"},
                {"conclusion": "success", "createdAt": "2026-12-11T02:00:00Z"},
                {"conclusion": "success", "createdAt": "2026-12-11T03:00:00Z"},
                {"conclusion": "", "createdAt": "2026-12-11T04:00:00Z"}]

        def fake_gh(args, cwd):
            if args[:2] == ["repo", "view"]:
                return {"nameWithOwner": "o/r", "defaultBranchRef": {"name": "main"}}
            if args[:2] == ["pr", "list"]:
                return prs
            if args[:2] == ["run", "list"]:
                return runs
            raise AssertionError(args)

        q = insights.github_quality(["/p"], datetime(2026, 12, 9, tzinfo=timezone.utc), gh=fake_gh)
        self.assertEqual(q["Q_merged_prs"], 5)
        self.assertEqual(q["Q2_revert_share"], round(1 / 4, 3))    # #3 reverted; reverts themselves not counted
        self.assertEqual(q["Q3_rework_share"], round(1 / 4, 3))    # #1 fixed by #2 within 7 days on the same file
        self.assertEqual(q["Q4_main_ci_failure_share"], 0.25)       # 1 of 4 finished runs

    def test_rework_ignores_docs_tests_and_hub_files(self):
        def pr(n, title, day, files):
            return {"number": n, "title": title, "mergedAt": f"2026-12-1{day}T10:00:00Z", "files": [{"path": f} for f in files]}
        prs = [pr(1, "feat(T-1): a", 0, ["docs/BACKLOG.md", "tests/e2e/smoke.e2e.mjs", "web/styles.css", "web/a.js"]),
               pr(2, "feat(T-2): b", 0, ["docs/BACKLOG.md", "web/styles.css", "web/b.js"]),
               pr(3, "feat(T-3): c", 0, ["web/styles.css", "web/c.js"]),
               pr(4, "fix(T-9): other", 1, ["docs/BACKLOG.md", "tests/e2e/smoke.e2e.mjs", "web/styles.css", "web/d.js"]),
               pr(5, "fix(T-2): b again", 2, ["web/b.js"])]

        def fake_gh(args, cwd):
            return {"nameWithOwner": "o/r", "defaultBranchRef": {"name": "main"}} if args[0] == "repo" else (prs if args[0] == "pr" else [])
        q = insights.github_quality(["/p"], datetime(2026, 12, 9, tzinfo=timezone.utc), gh=fake_gh)
        # only #2 is reworked (#5 fixes its own file); shared docs, tests and styles.css (4 PRs) do not count
        self.assertEqual(q["Q3_rework_share"], round(1 / 5, 3))

    def test_merged_prs_with_their_ci_state_and_the_prs_they_repair(self):
        def check(conclusion, run):
            return {"name": "ci", "conclusion": conclusion, "detailsUrl": f"https://github.com/o/r/actions/runs/{run}/job/9"}

        def pr(n, title, day, rollup, path):
            return {"number": n, "title": title, "mergedAt": f"2026-12-{day}T10:00:00Z", "files": [{"path": path}], "statusCheckRollup": rollup}
        prs = [pr(1, "feat: a", 10, [check("SUCCESS", 1), check("SKIPPED", 1)], "a.py"), pr(2, "fix: a again", 12, [check("FAILURE", 2)], "a.py"),
               pr(3, "feat: b", 12, [check("FAILURE", 3)], "b.py"), pr(4, "feat: c", 12, [], "c.py"), pr(5, "fix: a late", 25, [check("", 5)], "a.py")]

        def fake_gh(args, cwd):
            if args[0] == "repo":
                return {"nameWithOwner": "o/r", "defaultBranchRef": {"name": "main"}}
            if args[0] == "pr":
                return prs
            return {"jobs": [{"steps": [] if "/runs/3/" in args[1] else [{"conclusion": "failure"}]}]}
        rows = insights.merged_prs("/p", datetime(2026, 12, 9, tzinfo=timezone.utc), gh=fake_gh)
        self.assertEqual({r["number"]: r["ci"] for r in rows}, {1: "green", 2: "red", 3: "not started", 4: "none", 5: "pending"})
        self.assertEqual({r["number"]: r["repairs"] for r in rows if r["repairs"]}, {2: [1]})
        self.assertIsNone(insights.merged_prs("/p", None, gh=lambda args, cwd: None))
        dropped = [1]
        flaky = insights.merged_prs("/p", datetime(2026, 12, 9, tzinfo=timezone.utc), gh=lambda args, cwd: dropped.pop() and None if args[0] == "pr" and dropped else fake_gh(args, cwd))
        self.assertEqual(flaky, rows)

    def test_ci_runs_that_never_started_are_not_failures(self):
        runs = [{"databaseId": 1, "conclusion": "success", "createdAt": "2026-12-11T00:00:00Z"},
                {"databaseId": 2, "conclusion": "failure", "createdAt": "2026-12-11T01:00:00Z"},
                {"databaseId": 3, "conclusion": "failure", "createdAt": "2026-12-11T02:00:00Z"}]

        def fake_gh(args, cwd):
            if args[0] == "repo":
                return {"nameWithOwner": "o/r", "defaultBranchRef": {"name": "main"}}
            if args[0] == "pr":
                return []
            if args[0] == "run":
                return runs
            if args[0] == "api" and args[1].endswith("/runs/3/jobs"):
                return {"jobs": [{"conclusion": "failure", "steps": []}, {"conclusion": "skipped", "steps": []}]}
            if args[0] == "api":
                return {"jobs": [{"conclusion": "failure", "steps": [{"conclusion": "failure"}]}]}
            raise AssertionError(args)
        q = insights.github_quality(["/p"], datetime(2026, 12, 9, tzinfo=timezone.utc), gh=fake_gh)
        self.assertEqual(q["Q4_main_ci_failure_share"], 0.5)   # run 3 never started (billing): not a failure
        self.assertEqual(q["Q4_ci_runs_not_started"], 1)

    def test_verdict_variants_are_normalized(self):
        cases = {
            "VERDICT: CHANGES REQUESTED": "CHANGES REQUESTED",
            "**VERDICT: APPROVE** (security-reviewer still needed)": "APPROVED",
            "**Verdict: REQUEST CHANGES.** One major finding": "CHANGES REQUESTED",
            "**Verdict for 1f60fec: APPROVED.** No new blockers": "APPROVED",
            "VERDICT: APPROVED (PR #12)": "APPROVED",
            "VERDICT: NO-GO": "NO-GO",
            "The tests pass; I approve of the approach.": "",
        }
        for text, want in cases.items():
            self.assertEqual(insights.parse_verdict(text), want, text)

    def test_agent_row_verdict_cost_and_review_keys(self):
        self.assertEqual(len(self.agents), 2)
        a = next(a for a in self.agents if a["type"] == "qa-engineer")
        self.assertEqual((a["verdict"], a["issue_keys"], a["item"]), ("CHANGES REQUESTED", "GH-5 #12", "GH-5"))
        self.assertAlmostEqual(a["est_cost_usd"], 0.56, places=3)  # 1120 weighted sonnet units x $5e-4
        self.assertEqual(self.s1["review_spawns"], 2)

    def test_prices_fit_exactly_and_lead_cost_is_from_its_tokens(self):
        self.assertAlmostEqual(self.rates["claude-opus-5-5"]["per_unit"], 1e-3)
        self.assertAlmostEqual(self.rates["claude-sonnet-5-5"]["per_unit"], 5e-4)
        self.assertLess(self.rates["claude-opus-5-5"]["max_err"], 1e-9)
        self.assertAlmostEqual(self.s1["lead_cost_usd"], 4.48, places=2)
        self.assertAlmostEqual(self.s1["agents_cost_usd"], 0.84, places=2)

    def test_lead_context_and_call_mix(self):
        self.assertEqual((self.s1["requests_main"], self.s1["ctx_first"], self.s1["ctx_max"]), (8, 1010, 1010))
        self.assertEqual(self.s1["lead_model"], "claude-opus-5-5")  # to compare opus and sonnet leads
        # Agent x2, AskUserQuestion, Skill, gh pr create x2, gh pr merge = orchestrate; two rm commands = investigate
        self.assertEqual((self.s1["calls_orchestrate"], self.s1["calls_investigate"], self.s1["calls_hands_on"]), (7, 2, 0))

    def test_pr_is_mapped_to_its_issue_and_merged(self):
        self.assertEqual((self.s1["prs_created"], self.s1["prs_merged"]), (1, 1))
        items = {i["item"]: i for i in insights.item_rows(self.sessions, self.agents)}
        gh5 = items["GH-5"]  # the review of "PR 12" and of "#12 (GH-5)" are one item
        self.assertEqual((gh5["merged"], gh5["runs"], gh5["review_runs"]), (True, 2, 2))
        self.assertEqual(gh5["verdicts"], ["CHANGES REQUESTED", "APPROVED"])  # ordered by agent start time

    def test_security_routing_fields(self):
        sec = next(a for a in self.agents if a["type"] == "security-reviewer")
        self.assertEqual((sec["trigger_named"], sec["model_requested"], sec["item"]), (True, "opus", "GH-5"))
        qa = next(a for a in self.agents if a["type"] == "qa-engineer")
        self.assertFalse(qa["trigger_named"])

    def test_cli_writes_redacted_outputs(self):
        out = os.path.join(self.tmp.name, "out")
        insights.main(["--project", PROJECT, "--projects-root", self.root, "--out", out, "--plugin-repo", self.tmp.name])
        names = sorted(os.listdir(out))
        self.assertEqual(names, ["agents.csv", "events.jsonl", "metrics.json", "report.md", "sessions.csv"])
        texts = {}
        for n in names:
            with open(os.path.join(out, n), encoding="utf-8") as fh:
                texts[n] = fh.read()
        blob = "".join(texts.values())
        self.assertNotIn("TESTSECRET", blob)
        self.assertNotIn("me@example.com", blob)
        report = texts["report.md"]
        for heading in ("## 0. Summary", "## 1. Overview", "## 2. Approval prompts", "## 4. Lead", "## 5. Agents",
                        "## 6. Security review routing", "## 7. Work items", "## 9. Cost model", "## 10. What this data cannot"):
            self.assertIn(heading, report)
        self.assertIn("GH-5", report)

    def test_cost_is_unknown_when_no_session_has_cost_state(self):
        d = os.path.join(self.root, insights.encode_project_path(PROJECT))
        write_jsonl(os.path.join(d, "s1.jsonl"), [r for r in MAIN if r.get("type") != "cost-state"])
        sessions, agents, events, missing, rates = insights.collect([PROJECT], self.root)
        self.assertEqual(rates, {})
        self.assertTrue(all(a["est_cost_usd"] is None for a in agents))
        s1 = next(s for s in sessions if s["session"] == "s1")
        self.assertEqual((s1["cost_usd"], s1["cost_source"]), (None, "n/a"))
        report = insights.build_report(sessions, agents, events, missing, rates, [PROJECT], None)
        self.assertIn("| qa-engineer | 1 | 1 | n/a |", report)  # unknown, not $0.00
        self.assertNotIn("$0.00", report)

    def test_session_without_cost_state_is_estimated_from_fitted_prices(self):
        d = os.path.join(self.root, insights.encode_project_path(PROJECT))
        write_jsonl(os.path.join(d, "s4.jsonl"), [r for r in MAIN if r.get("type") != "cost-state"])
        sessions, *_ = insights.collect([PROJECT], self.root)
        s4 = next(s for s in sessions if s["session"] == "s4")
        self.assertEqual(s4["cost_source"], "estimate")
        self.assertAlmostEqual(s4["cost_usd"], 4.48, places=2)  # lead tokens only; s4 has no agents

    def test_stale_cost_state_is_topped_up_with_an_estimate(self):
        # Seen in a real session: cost-state written a third of the way in, the session went on.
        d = os.path.join(self.root, insights.encode_project_path(PROJECT))
        stale = {"type": "cost-state", "sessionId": "s5", "totalCostUSD": 2.24, "totalAPIDuration": 1,
                 "modelUsage": {"claude-opus-5-5": {"inputTokens": 40, "outputTokens": 400, "cacheReadInputTokens": 4000, "costUSD": 2.24}}}
        write_jsonl(os.path.join(d, "s5.jsonl"), [r for r in MAIN if r.get("type") != "cost-state"] + [stale])
        sessions, *_ = insights.collect([PROJECT], self.root)
        s5 = next(s for s in sessions if s["session"] == "s5")
        self.assertEqual(s5["cost_source"], "cost-state+estimate")
        self.assertAlmostEqual(s5["cost_usd"], 4.48, places=2)  # 2.24 recorded + 2240 more weighted units x $1e-3
        self.assertEqual(self.s1["cost_source"], "cost-state")  # tokens match: not stale

    def test_checkpoint_metrics(self):
        m = insights.checkpoint_metrics(self.sessions, self.agents, self.events)
        self.assertEqual((m["plugin_sessions"], m["merged_items"]), (1, 1))
        self.assertEqual(m["M1_prompts_per_session"], 2.0)          # one global-guard, one plugin-guard ask
        self.assertEqual(m["M2_prompts_approved_share"], 0.5)       # the PR prompt was rejected
        self.assertEqual(m["M7_review_runs_per_merged_item"], 2.0)
        self.assertEqual(m["M7_changes_requested_share"], 0.5)
        self.assertEqual(m["M9_lead_orchestrate_share"], round(7 / 9, 3))
        self.assertEqual((m["M11_security_trigger_named_share"], m["M11_security_opus_share"]), (1.0, 0.0))
        self.assertEqual(m["lead_models"], {"claude-opus-5-5": 1})

    def test_cli_filters_by_start_and_compares_with_baseline(self):
        out = os.path.join(self.tmp.name, "cp")
        base = os.path.join(self.tmp.name, "base.json")
        with open(base, "w") as fh:
            json.dump({"metrics": {"M1_prompts_per_session": 4.0}}, fh)
        insights.main(["--project", PROJECT, "--projects-root", self.root, "--out", out, "--plugin-repo", self.tmp.name,
                       "--started-since", "2026-12-01", "--baseline", base])
        with open(os.path.join(out, "metrics.json")) as fh:
            self.assertEqual(json.load(fh)["metrics"]["M1_prompts_per_session"], 2.0)
        with open(os.path.join(out, "report.md")) as fh:
            report = fh.read()
        self.assertIn("## 0b. Checkpoint metrics", report)
        self.assertIn("| M1_prompts_per_session | 2.0 | 4.0 | -50% | down |", report)
        sonnet = os.path.join(self.tmp.name, "cp3")
        insights.main(["--project", PROJECT, "--projects-root", self.root, "--out", sonnet, "--plugin-repo", self.tmp.name,
                       "--lead-model", "sonnet"])  # the fixture's lead runs on opus
        with open(os.path.join(sonnet, "metrics.json")) as fh:
            self.assertEqual(json.load(fh)["metrics"]["plugin_sessions"], 0)
        empty = os.path.join(self.tmp.name, "cp2")
        insights.main(["--project", PROJECT, "--projects-root", self.root, "--out", empty, "--plugin-repo", self.tmp.name,
                       "--started-since", "2026-12-02"])  # every fixture session started on 2026-12-01
        with open(os.path.join(empty, "metrics.json")) as fh:
            self.assertEqual(json.load(fh)["metrics"]["plugin_sessions"], 0)

    def test_plugin_version_at_session_start(self):
        from datetime import datetime, timezone
        t = lambda d: datetime(2026, 12, d, tzinfo=timezone.utc)
        hist = [(t(8), "1.1.0", "aaa"), (t(9), "1.2.0", "bbb")]
        self.assertEqual(insights.version_at(hist, t(8)), "1.1.0 (aaa)")
        self.assertEqual(insights.version_at(hist, t(10)), "1.2.0 (bbb)")
        self.assertEqual(insights.version_at(hist, t(7)), "before git history")
        self.assertEqual(insights.version_at([], t(7)), "unknown")

    def test_since_filter_and_missing_project(self):
        from datetime import datetime, timezone
        s, _, _, missing, _ = insights.collect([PROJECT, "/nope/x"], self.root, since=datetime(2027, 1, 1, tzinfo=timezone.utc))
        self.assertEqual(s, [])
        self.assertEqual(missing, ["/nope/x"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
