#!/usr/bin/env python3
"""Tests for tools/insights/insights.py on synthetic transcripts.

Run: python3 -I -B tools/insights/test_insights.py
"""
import json
import os
import sys
import tempfile
import unittest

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
                         tool_use("t4", "Agent", {"subagent_type": "dev-team-starter:security-reviewer", "description": "Security review GH-5", "prompt": "..."})]),
    result(300, "t3", "done"),
    result(310, "t4", "done"),
    assistant(311, "m4", [tool_use("t5", "Bash", {"command": "rm -rf ~"})]),
    result(312, "t5", "Permission for this command was denied by a built-in Claude Code safety check, not by the user.", True),
    {"type": "attachment", "timestamp": ts(313), "attachment": {"type": "agent_ask_notice", "lines": ["Agent abc123 is waiting for permission to use Bash."]}},
    {"type": "attachment", "timestamp": ts(314), "attachment": {"type": "agent_ask_notice", "lines": ["Agent abc123 is waiting for permission to use Bash."]}},
    assistant(320, "m5", [tool_use("t6", "AskUserQuestion", {"questions": [{"header": "Commit", "question": "q?"}]})]),
    result(380, "t6", "answered"),
    assistant(381, "m6", [tool_use("t7", "Skill", {"skill": "dev-team-starter:team-lead"})]),
    {"type": "cost-state", "sessionId": "s1", "totalCostUSD": 5.0, "totalAPIDuration": 60000, "modelUsage": {}},
    {"type": "cost-state", "sessionId": "s1", "totalCostUSD": 8.0, "totalAPIDuration": 120000,
     "modelUsage": {"claude-opus-5-5": {"costUSD": 7.0}, "claude-sonnet-5-5": {"costUSD": 1.0}}},
    {"type": "system", "subtype": "api_error", "timestamp": ts(390)},
]

QA_AGENT = [
    assistant(100, "q1", [{"type": "text", "text": "Looking"}], model="claude-sonnet-5-5"),
    assistant(200, "q2", [{"type": "text", "text": "VERDICT: CHANGES REQUESTED\nfindings..."}], model="claude-sonnet-5-5"),
]
QA_META = {"agentType": "dev-team-starter:qa-engineer", "toolUseId": "t3", "description": "Review PR #12 (GH-5)",
           "model": "claude-sonnet-5-5", "finished": True, "requestShape": "background", "worktreePath": "/x"}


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
        # a worktree dir of the same project (included) and a similarly named project (excluded)
        write_jsonl(os.path.join(self.root, enc + "--claude-worktrees-agent-x", "s2.jsonl"), [assistant(0, "w1", [])])
        write_jsonl(os.path.join(self.root, enc + "2", "s3.jsonl"), [assistant(0, "z1", [])])
        self.sessions, self.agents, self.events, self.missing = insights.collect([PROJECT], self.root)
        self.s1 = next(s for s in self.sessions if s["session"] == "s1")

    def tearDown(self):
        self.tmp.cleanup()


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
        self.assertEqual(self.s1["cost_usd"], 8.0)
        self.assertTrue(self.s1["uses_plugin"])
        self.assertEqual(self.s1["plugin_skills"], "team-lead")
        main = insights.analyze_file(os.path.join(self.root, insights.encode_project_path(PROJECT), "s1.jsonl"), "p", "s1", "main")
        self.assertEqual(main["tokens"]["claude-opus-5-5"]["output"], 600)  # 6 unique message ids x 100

    def test_agent_row_verdict_cost_and_review_keys(self):
        self.assertEqual(len(self.agents), 1)
        a = self.agents[0]
        self.assertEqual((a["type"], a["verdict"], a["issue_keys"]), ("qa-engineer", "CHANGES REQUESTED", "GH-5 #12"))
        self.assertAlmostEqual(a["est_cost_usd"], 1.0, places=3)  # only sonnet user in the session
        self.assertEqual(self.s1["review_spawns"], 2)

    def test_cli_writes_redacted_outputs(self):
        out = os.path.join(self.tmp.name, "out")
        insights.main(["--project", PROJECT, "--projects-root", self.root, "--out", out])
        names = sorted(os.listdir(out))
        self.assertEqual(names, ["agents.csv", "events.jsonl", "report.md", "sessions.csv"])
        texts = {}
        for n in names:
            with open(os.path.join(out, n), encoding="utf-8") as fh:
                texts[n] = fh.read()
        blob = "".join(texts.values())
        self.assertNotIn("TESTSECRET", blob)
        self.assertNotIn("me@example.com", blob)
        report = texts["report.md"]
        for heading in ("## 1. Overview", "## 2. Approval prompts", "## 4. Agents", "## 5. Work items", "## 7. What this data cannot"):
            self.assertIn(heading, report)
        self.assertIn("GH-5", report)

    def test_agent_cost_is_unknown_without_cost_state(self):
        d = os.path.join(self.root, insights.encode_project_path(PROJECT))
        write_jsonl(os.path.join(d, "s1.jsonl"), [r for r in MAIN if r.get("type") != "cost-state"])
        _, agents, _, _ = insights.collect([PROJECT], self.root)
        self.assertIsNone(agents[0]["est_cost_usd"])
        report = insights.build_report(*insights.collect([PROJECT], self.root), [PROJECT], None)
        self.assertIn("(1 n/a)", report)

    def test_since_filter_and_missing_project(self):
        from datetime import datetime, timezone
        s, _, _, missing = insights.collect([PROJECT, "/nope/x"], self.root, since=datetime(2027, 1, 1, tzinfo=timezone.utc))
        self.assertEqual(s, [])
        self.assertEqual(missing, ["/nope/x"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
