#!/usr/bin/env python3
"""Tests for hooks/scripts/team_log.py. Run: python3 -I -B hooks/tests/test_team_log.py"""
import importlib.util
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import time
import unittest

SCRIPT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts", "team_log.py")
spec = importlib.util.spec_from_file_location("team_log", SCRIPT)
team_log = importlib.util.module_from_spec(spec)
spec.loader.exec_module(team_log)

GOOD_DEV = """Work done.

```handoff
item: T-12
result: done
branch: feat/T-12-x
commit: abc1234
synced: main @ 9f8e7d6
checks: npm test pass
  npm run lint pass
proof: double booking is refused: removed the overlap check, slots.test.ts failed
docs: README.md "Booking" updated
next: qa-engineer
```"""
GOOD_QA = "VERDICT: APPROVED\n```handoff\nitem: PR #7\nresult: approved\nchecks: all pass\nfindings: none\nnext: team-lead\n```"


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = os.path.realpath(tmp.name)
        self.project = os.path.join(self.root, "proj")
        self.data = os.path.join(self.root, "data")
        os.makedirs(os.path.join(self.project, ".claude"))
        self.config({"language": {"user": "en"}})
        self.base = os.path.join(self.data, "live", team_log.live_dir(self.project).rsplit("/", 1)[-1])

    def config(self, cfg):
        with open(os.path.join(self.project, ".claude", "dev-team.json"), "w", encoding="utf-8") as fh:
            json.dump(cfg, fh)

    def fire(self, name, cwd=None, **fields):
        event = {"hook_event_name": name, "session_id": "s1", "cwd": cwd or self.project, **fields}
        env = {**os.environ, "DEV_TEAM_INSIGHTS_DIR": self.data}
        env.pop("CLAUDE_PROJECT_DIR", None)
        res = subprocess.run([sys.executable, "-I", "-B", SCRIPT], input=json.dumps(event), capture_output=True, text=True,
                             timeout=20, env=env)
        self.assertEqual((res.returncode, res.stderr), (0, ""))
        return json.loads(res.stdout) if res.stdout.strip() else None

    def stop(self, role, text, **fields):
        return self.fire("SubagentStop", agent_id="a1b2c3d4", agent_type=f"dev-team-starter:{role}", last_assistant_message=text,
                         stop_hook_active=fields.pop("active", False), background_tasks=fields.pop("tasks", []), **fields)

    def log(self):
        path = os.path.join(self.base, "events.jsonl")
        if not os.path.exists(path):
            return []
        with open(path, encoding="utf-8") as fh:
            return [json.loads(line) for line in fh]


class Handoff(Base):
    def test_complete_handoff_is_stored_under_its_item(self):
        self.assertIsNone(self.stop("backend-developer", GOOD_DEV))
        row = self.log()[-1]
        self.assertEqual((row["event"], row["item"], row["result"], row["complete"]), ("agent_stop", "T-12", "done", True))
        self.assertIn(os.sep + os.path.join("handoffs", "T-12") + os.sep, row["report"])
        with open(row["report"], encoding="utf-8") as fh:
            self.assertIn("feat/T-12-x", fh.read())
        self.assertIsNone(self.stop("qa-engineer", GOOD_QA))
        self.assertEqual(self.log()[-1]["item"], "7")

    def test_missing_fields_are_sent_back_once_then_accepted_as_incomplete(self):
        text = GOOD_DEV.replace("commit: abc1234\n", "")
        out = self.stop("backend-developer", text)
        self.assertEqual(out["decision"], "block")
        self.assertIn("commit", out["reason"])
        self.assertIsNone(self.stop("backend-developer", text, active=True))
        self.assertEqual([r["event"] for r in self.log()], ["handoff_returned", "agent_stop"])
        self.assertFalse(self.log()[-1]["complete"])

    def test_no_block_bad_result_and_blocked_without_needs(self):
        self.assertIn("item", self.stop("qa-engineer", "VERDICT: APPROVED")["reason"])
        self.assertIn("result (one of", self.stop("qa-engineer", GOOD_QA.replace("approved\n", "looks fine\n"))["reason"])
        self.assertIn("needs", self.stop("backend-developer", GOOD_DEV.replace("result: done", "result: blocked"))["reason"])

    def test_a_developer_says_how_the_tests_were_proven_and_which_documents_were_checked(self):
        lines = {f: next(line for line in GOOD_DEV.splitlines() if line.startswith(f + ":")) for f in ("proof", "docs")}
        for role in ("backend-developer", "frontend-developer"):
            for field, line in lines.items():
                missing = self.stop(role, GOOD_DEV.replace(line + "\n", ""))["reason"]
                self.assertIn(field + " (", missing)                # the request explains the field to an agent that never read about it
                for empty in ("none", "None.", "n/a", "`none`"):
                    self.assertIn(field + " (", self.stop(role, GOOD_DEV.replace(line, f"{field}: {empty}"))["reason"], empty)
                self.assertIsNone(self.stop(role, GOOD_DEV.replace(line, f"{field}: none, only a label changed; searched for \"Sumbit\"")))
                self.assertIsNone(self.stop(role, GOOD_DEV.replace(line, f"{field}: none").replace("result: done", "result: blocked\nneeds: a key")))
        self.assertIsNone(self.stop("qa-engineer", GOOD_QA))

    def test_the_example_in_the_playbook_passes_the_check(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(SCRIPT)))
        with open(os.path.join(root, "skills", "team-playbook", "SKILL.md"), encoding="utf-8") as fh:
            fields = team_log.parse_handoff(fh.read())
        self.assertEqual(team_log.handoff_problems("backend-developer", fields), [])

    def test_a_rejection_names_known_causes_and_they_are_counted(self):
        rejected = GOOD_QA.replace("VERDICT: APPROVED", "VERDICT: CHANGES REQUESTED").replace("result: approved", "result: changes-requested")
        reason = self.stop("qa-engineer", rejected)["reason"]
        self.assertIn("causes", reason)
        self.assertIn("stale-docs", reason)                       # the request lists the codes to choose from
        self.assertIn("typo", self.stop("qa-engineer", rejected.replace("next:", "causes: typo 2\nnext:"))["reason"])
        self.assertEqual(self.stop("qa-engineer", rejected.replace("next:", "causes: none\nnext:"))["decision"], "block")
        self.assertIsNone(self.stop("qa-engineer", rejected.replace("next:", "causes: stale-docs 2 (README, ADR), weak-test\nnext:")))
        self.assertEqual(self.log()[-1]["causes"], {"stale-docs": 2, "weak-test": 1})
        self.assertIsNone(self.stop("qa-engineer", GOOD_QA))       # an approval needs no causes
        self.assertNotIn("causes", self.log()[-1])

    def test_the_cause_codes_in_the_playbook_are_the_ones_the_hook_accepts(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(SCRIPT)))
        with open(os.path.join(root, "skills", "team-playbook", "references", "review-causes.md"), encoding="utf-8") as fh:
            codes = re.findall(r"^\| `([a-z-]+)` \|", fh.read(), re.M)
        self.assertEqual(codes, list(team_log.insights().CAUSES))

    def test_other_agents_are_never_sent_back(self):
        self.assertIsNone(self.fire("SubagentStop", agent_id="x", agent_type="Explore", last_assistant_message="hi"))
        self.assertIsNone(self.fire("SubagentStop", agent_id="x", agent_type="dev-team-starter:scout", last_assistant_message="hi"))
        self.assertIsNone(self.fire("SubagentStop", agent_id="x", agent_type="qa-engineer", last_assistant_message="another plugin's"))

    def test_agent_waiting_for_its_background_work_is_not_sent_back(self):
        self.assertIsNone(self.stop("backend-developer", "Waiting for the tests", tasks=[{"id": "1"}]))
        self.assertEqual(self.log()[-1]["event"], "agent_pause")

    def transcript(self, text):
        path = os.path.join(self.root, "agent-a1b2c3d4.jsonl")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
        return path

    # As recorded with Claude Code 2.1.355: the list belongs to the session and holds the stopping agent itself.
    SESSION_TASKS = [{"id": "a1b2c3d4", "type": "subagent", "status": "running", "agent_type": "dev-team-starter:qa-engineer"},
                     {"id": "a9999999", "type": "subagent", "status": "running", "agent_type": "general-purpose"},
                     {"id": "b2405cqf5", "type": "shell", "status": "running", "command": "gh pr checks 7 --watch"}]

    def test_tasks_of_the_lead_and_of_other_agents_do_not_hide_a_report(self):
        fields = {"tasks": self.SESSION_TASKS, "agent_transcript_path": self.transcript("{}")}
        self.assertIsNone(self.stop("qa-engineer", GOOD_QA, **fields))
        self.assertEqual((self.log()[-1]["event"], self.log()[-1]["complete"]), ("agent_stop", True))
        self.assertEqual(self.stop("qa-engineer", "VERDICT: APPROVED", **fields)["decision"], "block")

    def test_only_its_own_task_pauses_an_agent_and_never_a_complete_report(self):
        fields = {"tasks": self.SESSION_TASKS, "agent_transcript_path": self.transcript("Command running in background with ID: b2405cqf5.")}
        self.assertIsNone(self.stop("qa-engineer", "Waiting for the checks", **fields))
        self.assertEqual(self.log()[-1]["event"], "agent_pause")
        self.assertIsNone(self.stop("qa-engineer", GOOD_QA, **fields))
        self.assertEqual(self.log()[-1]["event"], "agent_stop")

    def test_the_same_report_sent_as_text_and_then_through_the_tool_is_stored_once(self):
        self.stop("qa-engineer", GOOD_QA)
        self.stop("qa-engineer", GOOD_QA)
        self.stop("qa-engineer", GOOD_QA.replace("findings: none", "findings: 1 nit"))
        self.assertEqual([r["event"] for r in self.log()], ["agent_stop"] * 3)
        self.assertEqual(["complete" in r for r in self.log()], [True, False, True])

    def test_secrets_are_redacted_and_item_cannot_leave_the_folder(self):
        secret = "ghp_" + "a" * 36
        self.stop("backend-developer", GOOD_DEV.replace("T-12\n", "../../../etc/T-9/../x\n") + f"\ntoken {secret}")
        report = self.log()[-1]["report"]
        self.assertTrue(report.startswith(os.path.join(self.base, "handoffs", "T-9") + os.sep))
        with open(report, encoding="utf-8") as fh:
            self.assertNotIn(secret, fh.read())
        self.assertEqual(stat.S_IMODE(os.stat(report).st_mode), 0o600)


class Approvals(Base):
    ASK = {"tool_name": "Bash", "tool_input": {"command": "git push origin feat/secret-name"}, "agent_id": "a1",
           "agent_type": "dev-team-starter:qa-engineer"}

    def pending(self):
        folder = os.path.join(self.base, "pending")
        return os.listdir(folder) if os.path.isdir(folder) else []

    def test_wait_excludes_the_run_time_and_no_command_is_stored(self):
        self.fire("PermissionRequest", **self.ASK)
        self.assertEqual(len(self.pending()), 1)
        path = os.path.join(self.base, "pending", self.pending()[0])
        with open(path, encoding="utf-8") as fh:
            row = json.load(fh)
        row["asked"] -= 100
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(row, fh)
        self.fire("PostToolUse", **self.ASK, duration_ms=60000)
        self.assertEqual(self.pending(), [])
        done = self.log()[-1]
        self.assertEqual((done["event"], done["category"], done["ran_s"]), ("answered", "git push", 60.0))
        self.assertAlmostEqual(done["wait_s"], 40, delta=5)
        with open(os.path.join(self.base, "events.jsonl"), encoding="utf-8") as fh:
            self.assertNotIn("secret-name", fh.read())

    def test_rewritten_command_still_closes_the_only_open_prompt(self):
        self.fire("PermissionRequest", **self.ASK)
        self.fire("PostToolUse", **{**self.ASK, "tool_input": {"command": "rtk git push"}}, duration_ms=5)
        self.assertEqual(self.pending(), [])

    def test_another_agents_tool_does_not_close_it(self):
        self.fire("PermissionRequest", **self.ASK)
        self.fire("PostToolUse", **{**self.ASK, "agent_id": "a2"}, duration_ms=5)
        self.fire("Stop")                                   # the lead ended its turn; the agent still waits
        self.assertEqual(len(self.pending()), 1)
        self.fire("SessionEnd")
        self.assertEqual(self.pending(), [])

    def test_alert_only_while_open_and_once_for_many_prompts(self):
        self.config({"language": {"user": "he"}})
        self.fire("PermissionRequest", **self.ASK)
        os.environ["DEV_TEAM_INSIGHTS_DIR"] = self.data
        self.addCleanup(os.environ.pop, "DEV_TEAM_INSIGHTS_DIR")
        sent, event = [], {"session_id": "s1", **self.ASK}

        def run():
            team_log.alert(self.base, self.project, event, minutes=(0,), sleep=lambda s: None, send=lambda *a: sent.append(a))
        run()
        run()
        self.assertEqual(len(sent), 1)
        self.assertIn("proj", sent[0][0])
        self.assertIn("qa-engineer", sent[0][1])
        os.remove(os.path.join(self.base, "last_alert"))
        self.fire("SessionEnd")
        run()
        self.assertEqual(len(sent), 1)


class Scope(Base):
    def test_silent_without_a_team_config_and_worktree_maps_to_the_project(self):
        other = os.path.join(self.root, "other")
        os.makedirs(other)
        self.fire("SubagentStart", cwd=other, agent_id="a", agent_type="x")
        self.assertFalse(os.path.exists(self.data))
        tree = os.path.join(self.project, ".claude", "worktrees", "agent-1")
        os.makedirs(tree)
        self.fire("SubagentStart", cwd=tree, agent_id="a", agent_type="x", transcript_path="/t.jsonl")
        self.assertEqual(self.log()[0]["project"], self.project)

    def test_bad_input_fails_open(self):
        res = subprocess.run([sys.executable, "-I", "-B", SCRIPT], input="not json", capture_output=True, text=True, timeout=20)
        self.assertEqual((res.returncode, res.stdout), (0, ""))
        self.assertIn("team log error", res.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=1)
