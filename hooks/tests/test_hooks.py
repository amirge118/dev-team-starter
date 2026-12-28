#!/usr/bin/env python3
"""End-to-end tests for the dev-team-starter hooks.

Runs the real hook scripts as subprocesses with hook-event JSON on stdin, in a
temporary git repository. Run: python3 -I hooks/tests/test_hooks.py
"""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
GUARD = os.path.join(ROOT, "hooks", "scripts", "guard.py")
SESSION = os.path.join(ROOT, "hooks", "scripts", "session_start.py")

CONFIG = {
    "schema_version": 1,
    "project": {"name": "demo"},
    "language": {"user": "he", "docs": "en"},
    "stack": {"pack": "nextjs-supabase"},
    "branches": {"integration": "develop", "production": "prod"},
    "tracker": {"type": "local"},
    "integrations": {
        "supabase": {"enabled": True, "staging_project_ref": "stagingref123", "production_project_ref": "prodref999"},
        "figma": {"enabled": True},
    },
    "gates": {"plan": True, "design": False, "release": True},
    "guard": {"extra_ask_patterns": ["\\bmake\\s+deploy\\b"]},
    "approvals": {"agents_commit_feature_branches": True, "agents_push_and_open_prs": True, "lead_merges_to_integration": True},
}


def run(script, event, project):
    env = {"PATH": os.environ["PATH"], "CLAUDE_PROJECT_DIR": project, "CLAUDE_PLUGIN_ROOT": ROOT, "HOME": os.environ.get("HOME", "")}
    res = subprocess.run([sys.executable, "-I", script], input=json.dumps(event), capture_output=True, text=True, env=env, timeout=60)
    return res


def decision(res):
    if not res.stdout.strip():
        return None
    return json.loads(res.stdout)["hookSpecificOutput"]["permissionDecision"]


class GuardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.project = cls.tmp.name
        os.makedirs(os.path.join(cls.project, ".claude"))
        with open(os.path.join(cls.project, ".claude", "dev-team.json"), "w") as fh:
            json.dump(CONFIG, fh)
        g = lambda *a: subprocess.run(["git", *a], cwd=cls.project, check=True, capture_output=True)
        g("init", "-q")
        g("config", "user.email", "test@example.invalid")
        g("config", "user.name", "test")
        with open(os.path.join(cls.project, "README.md"), "w") as fh:
            fh.write("demo\n")
        g("add", "README.md")
        g("commit", "-qm", "init")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def bash(self, command):
        return decision(run(GUARD, {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": self.project}, self.project))

    def mcp(self, name, tool_input):
        return decision(run(GUARD, {"tool_name": name, "tool_input": tool_input, "cwd": self.project}, self.project))

    def write(self, path, content):
        return decision(run(GUARD, {"tool_name": "Write", "tool_input": {"file_path": path, "content": content}, "cwd": self.project}, self.project))

    # --- Bash: asks
    def test_ask_production_and_destructive_bash(self):
        for cmd in [
            "git push --force origin feat/T-1-x",
            "git push origin prod",
            "git push origin HEAD:develop",
            "git reset --hard HEAD~1",
            "vercel deploy --prod",
            "vercel promote https://x.vercel.app",
            "supabase db push",
            "supabase functions deploy hello --project-ref prodref999",
            "psql $DB -c 'DROP TABLE users'",
            "supabase db execute 'delete from bookings'",
            "gh repo delete me/app --yes",
            "terraform destroy",
            "make deploy",  # project extra pattern
        ]:
            with self.subTest(cmd=cmd):
                self.assertEqual(self.bash(cmd), "ask")

    # --- Bash: allowed (no decision)
    def test_allow_normal_bash(self):
        for cmd in [
            "git push -u origin feat/T-12-time-slot-picker",
            "git status",
            "pnpm test",
            "supabase db push --dry-run",
            "supabase functions deploy hello --project-ref stagingref123",
            "rg 'DROP TABLE' docs/",
            "psql $DB -c 'delete from bookings where id = 1'",
            "vercel deploy",
            "rm -rf ./node_modules",
            "gh pr merge 12 --squash --delete-branch",
        ]:
            with self.subTest(cmd=cmd):
                self.assertIsNone(self.bash(cmd))

    # --- heredoc bodies: text is not a command, but code that runs still is
    def test_heredoc_text_is_not_a_command(self):
        # Seen in real sessions: scripts that edit docs, PR bodies and files that only mention risky commands.
        for cmd in [
            "python3 - <<'EOF'\np='docs/STATUS.md'; s=open(p).read()\ns=s.replace('x', 'never git push --force or git push origin prod; make deploy')\nopen(p,'w').write(s)\nEOF",
            "python3 -I -B - <<'PYEOF'\nprint('run git push origin prod now')\nPYEOF",
            "gh pr create --base develop --title x --body-file - <<'EOF'\nRollback: git push --force origin prod; terraform destroy\nEOF",
            "cat > docs/runbook.md <<'EOF'\nterraform destroy\nsupabase db push\nEOF",
        ]:
            with self.subTest(cmd=cmd[:40]):
                self.assertIsNone(self.bash(cmd))

    def test_heredoc_that_runs_is_still_checked(self):
        for cmd in [
            "bash <<'EOF'\ngit push --force origin feat/x\nEOF",
            "ssh host <<EOF\nterraform destroy\nEOF",
            "psql $DB <<'EOF'\nDROP TABLE users;\nEOF",
            "python3 - <<'EOF'\nimport subprocess\nsubprocess.run('git push --force origin feat/x', shell=True)\nEOF",
            "node - <<'EOF'\nrequire('child_process').execSync('git push --force origin feat/x')\nEOF",
            "cat > deploy.sh <<'EOF'\ngit push --force origin feat/x\nEOF\nbash deploy.sh",
            "cat > go.py <<'EOF'\nprint('terraform destroy')\nEOF\npython3 go.py && terraform destroy",
        ]:
            with self.subTest(cmd=cmd[:40]):
                self.assertEqual(self.bash(cmd), "ask")

    # --- commit secret scan
    def test_commit_with_secret_is_denied_and_clean_commit_allowed(self):
        cfg_path = os.path.join(self.project, "config.ts")
        with open(cfg_path, "w") as fh:
            fh.write('export const key = "ghp_' + "A" * 36 + '";\n')
        subprocess.run(["git", "add", "config.ts"], cwd=self.project, check=True)
        self.assertEqual(self.bash("git commit -m 'feat: add config [T-1]'"), "deny")
        with open(cfg_path, "w") as fh:
            fh.write("export const key = process.env.API_KEY;\n")
        subprocess.run(["git", "add", "config.ts"], cwd=self.project, check=True)
        self.assertIsNone(self.bash("git commit -m 'feat: add config [T-1]'"))

    def test_env_reference_is_not_a_secret_and_hits_name_the_right_file(self):
        g = lambda *a: subprocess.run(["git", *a], cwd=self.project, check=True, capture_output=True)
        with open(os.path.join(self.project, "config.yaml"), "w") as fh:
            fh.write("api_key: os.environ/ANTHROPIC_API_KEY\n")
        with open(os.path.join(self.project, "other.md"), "w") as fh:
            fh.write("plain text\n")
        g("add", "config.yaml", "other.md")
        try:
            self.assertIsNone(self.bash("git commit -m 'chore: env reference'"))
            leak = "API_KEY=" + "Zq8" * 8
            with open(os.path.join(self.project, "leak.env.txt"), "w") as fh:
                fh.write(leak + "\n")
            g("add", "leak.env.txt")
            res = run(GUARD, {"tool_name": "Bash", "tool_input": {"command": "git commit -m x"}, "cwd": self.project}, self.project)
            reason = json.loads(res.stdout)["hookSpecificOutput"]["permissionDecisionReason"]
            self.assertIn("leak.env.txt", reason)
            self.assertNotIn("other.md", reason)
        finally:
            g("reset", "-q", "HEAD", "--", ".")
            for f in ("config.yaml", "other.md", "leak.env.txt"):
                os.remove(os.path.join(self.project, f))

    def test_commit_of_env_file_is_denied(self):
        with open(os.path.join(self.project, ".env.local"), "w") as fh:
            fh.write("NEXT_PUBLIC_SITE_URL=http://localhost:3000\n")
        subprocess.run(["git", "add", "-f", ".env.local"], cwd=self.project, check=True)
        try:
            self.assertEqual(self.bash("git commit -m 'chore: env'"), "deny")
        finally:
            subprocess.run(["git", "rm", "-q", "--cached", ".env.local"], cwd=self.project, check=True)

    # --- Write/Edit
    def test_write_rules(self):
        self.assertEqual(self.write(".env.local", "A=1\n"), "ask")
        self.assertIsNone(self.write(".env.example", "SUPABASE_SERVICE_ROLE_KEY=\n"))
        self.assertEqual(self.write("src/x.ts", "const k = 'sk_live_" + "a" * 24 + "';"), "ask")
        self.assertIsNone(self.write("src/x.ts", "export const ok = 1;\n"))

    # --- MCP
    def test_mcp_rules(self):
        self.assertEqual(self.mcp("mcp__Supabase__apply_migration", {"project_id": "prodref999", "query": "create table t(id int)"}), "ask")
        self.assertIsNone(self.mcp("mcp__Supabase__apply_migration", {"project_id": "stagingref123", "query": "create table t(id int)"}))
        self.assertEqual(self.mcp("mcp__Supabase__execute_sql", {"project_id": "stagingref123", "query": "drop table t"}), "ask")
        self.assertEqual(self.mcp("mcp__Supabase__delete_branch", {"branch_id": "x"}), "ask")
        self.assertEqual(self.mcp("mcp__Supabase__create_branch", {"project_id": "stagingref123"}), "ask")
        self.assertIsNone(self.mcp("mcp__github__create_branch", {"branch": "feat/x"}))
        self.assertIsNone(self.mcp("mcp__Supabase__list_tables", {"project_id": "prodref999"}))
        self.assertIsNone(self.mcp("mcp__context7__query-docs", {"query": "how to drop table safely"}))
        self.assertEqual(self.mcp("mcp__Vercel__deploy_to_vercel", {"target": "production"}), "ask")
        self.assertIsNone(self.mcp("mcp__Atlassian__createJiraIssue", {"summary": "Add picker"}))

    def test_invalid_input_fails_open(self):
        res = subprocess.run([sys.executable, "-I", GUARD], input="not json", capture_output=True, text=True)
        self.assertEqual(res.returncode, 0)
        self.assertEqual(res.stdout.strip(), "")


class ApprovalTests(unittest.TestCase):
    def test_push_pr_and_merge_ask_when_not_approved(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, ".claude"))
            cfg = dict(CONFIG, approvals={"agents_commit_feature_branches": True, "agents_push_and_open_prs": False, "lead_merges_to_integration": False})
            with open(os.path.join(d, ".claude", "dev-team.json"), "w") as fh:
                json.dump(cfg, fh)
            for cmd in ["git push -u origin feat/T-12-x", "gh pr create --base develop --title x", "gh pr merge 12 --squash"]:
                with self.subTest(cmd=cmd):
                    res = run(GUARD, {"tool_name": "Bash", "tool_input": {"command": cmd}, "cwd": d}, d)
                    self.assertEqual(decision(res), "ask")
            self.assertIsNone(decision(run(GUARD, {"tool_name": "Bash", "tool_input": {"command": "git commit -m x"}, "cwd": d}, d)))

    def test_commit_asks_when_not_approved_and_only_with_a_config(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, ".claude"))
            cfg = dict(CONFIG, approvals={"agents_commit_feature_branches": False, "agents_push_and_open_prs": True, "lead_merges_to_integration": True})
            with open(os.path.join(d, ".claude", "dev-team.json"), "w") as fh:
                json.dump(cfg, fh)
            ask = lambda c: decision(run(GUARD, {"tool_name": "Bash", "tool_input": {"command": c}, "cwd": d}, d))
            for cmd in ["git commit -m 'feat: x'", "git add a.txt && git commit -m x", "bash <<'EOF'\ngit commit -m x\nEOF"]:
                with self.subTest(cmd=cmd):
                    self.assertEqual(ask(cmd), "ask")
            self.assertIsNone(ask("git status"))
            # Text that only mentions a commit inside a heredoc written to a file is not a commit.
            self.assertIsNone(ask("cat > notes.py <<'EOF'\nrun('git add a.txt && git commit -m x')\nEOF"))
        with tempfile.TemporaryDirectory() as d:
            # No config: the plugin does not gate commits in projects that never set it up.
            self.assertIsNone(decision(run(GUARD, {"tool_name": "Bash", "tool_input": {"command": "git commit -m x"}, "cwd": d}, d)))

    def test_production_environment_access_asks(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, ".claude"))
            cfg = dict(CONFIG, environments=[
                {"name": "agent-lab", "kind": "vm", "production": True,
                 "access_patterns": [r"\blimactl\s+(?:shell|copy|stop|delete)\b[^|;&]*\bagent-lab\b(?!-)", "[("]},
                {"name": "rehearsal", "kind": "vm", "production": False, "access_patterns": [r"\blimactl\s+shell\s+agent-lab-rebuild\b"]},
            ])
            with open(os.path.join(d, ".claude", "dev-team.json"), "w") as fh:
                json.dump(cfg, fh)
            ask = lambda c: decision(run(GUARD, {"tool_name": "Bash", "tool_input": {"command": c}, "cwd": d}, d))
            self.assertEqual(ask("limactl shell agent-lab sudo systemctl restart hermes-gateway"), "ask")
            self.assertIsNone(ask("limactl shell agent-lab-rebuild true"))  # non-production environment
            self.assertIsNone(ask("limactl list"))
            res = run(GUARD, {"tool_name": "Bash", "tool_input": {"command": "ls"}, "cwd": d}, d)
            self.assertIn("invalid access pattern", res.stderr)  # a bad regex is reported, not fatal

    def test_missing_config_defaults_to_ask_for_push(self):
        with tempfile.TemporaryDirectory() as d:
            res = run(GUARD, {"tool_name": "Bash", "tool_input": {"command": "git push origin feat/x"}, "cwd": d}, d)
            self.assertEqual(decision(res), "ask")


class EffectiveRepoTests(unittest.TestCase):
    """Commands that act on another folder than the hook event's cwd (agents in worktrees)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = os.path.realpath(self.tmp.name)
        self.main, self.wt = os.path.join(base, "main"), os.path.join(base, "work tree")
        self.remote = os.path.join(base, "remote.git")
        os.makedirs(os.path.join(self.main, ".claude"))
        self.config(protect=False)
        subprocess.run(["git", "init", "-q", "--bare", self.remote], check=True)
        self.git(self.main, "init", "-q", "-b", "main")
        self.git(self.main, "config", "user.email", "test@example.invalid")
        self.git(self.main, "config", "user.name", "test")
        self.git(self.main, "remote", "add", "origin", self.remote)
        self.git(self.main, "add", ".")
        self.git(self.main, "commit", "-qm", "init")
        self.git(self.main, "push", "-q", "origin", "main")
        self.git(self.main, "worktree", "add", "-q", "-b", "feat/x", self.wt)

    def config(self, protect):
        cfg = dict(CONFIG, branches={"integration": "main", "production": "main"}, guard={"protect_main_checkout": protect})
        with open(os.path.join(self.main, ".claude", "dev-team.json"), "w") as fh:
            json.dump(cfg, fh)

    def git(self, cwd, *args):
        subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)

    def leak(self, commit=False):
        with open(os.path.join(self.wt, "leak.ts"), "w") as fh:
            # Built at run time, with enough entropy for gitleaks to treat it as a real token.
            fh.write('export const k = "ghp_' + hashlib.sha256(b"test").hexdigest()[:36] + '";\n')
        self.git(self.wt, "add", "leak.ts")
        if commit:
            self.git(self.wt, "commit", "-qm", "leak")

    def ask(self, command, cwd=None):
        return decision(run(GUARD, {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": cwd or self.main}, self.main))

    def test_commit_secret_check_follows_the_target_folder(self):
        self.leak()
        for cmd in [
            f"cd '{self.wt}' && git commit -m x",
            f"git -C '{self.wt}' commit -m x",
            f"W='{self.wt}'\ngit -C \"$W\" commit -m x",
            f"# don't push yet\ncd \"{self.wt}\"\ngit commit -m x",
        ]:
            with self.subTest(cmd=cmd):
                self.assertEqual(self.ask(cmd), "deny")
        # The secret is staged in the worktree only: a commit in the main checkout is clean.
        self.assertIsNone(self.ask(f"cd '{self.main}' && git commit -m x", cwd=self.wt))

    def test_rules_see_through_git_global_options(self):
        helper = "git -c credential.helper= -c 'credential.helper=!gh auth git-credential'"
        for cmd in [
            f"{helper} push origin main",
            f"git -C '{self.wt}' push --force origin feat/x",
            f"git -C '{self.wt}' reset --hard HEAD~1",
            "git --no-pager push origin HEAD:main",
        ]:
            with self.subTest(cmd=cmd):
                self.assertEqual(self.ask(cmd), "ask")
        self.assertIsNone(self.ask(f"{helper} push -u origin feat/x", cwd=self.wt))

    def test_push_scans_every_unpushed_commit(self):
        self.leak(commit=True)
        self.git(self.wt, "rm", "-q", "leak.ts")
        self.git(self.wt, "commit", "-qm", "remove leak")  # gone from the files, still in the history CI scans
        for cmd, cwd in [
            ("git push -u origin feat/x", self.wt),
            ("git push -u origin feat/x", self.main),  # pushes the branch, not this checkout's HEAD
            (f"cd '{self.wt}' && git push", self.main),
            (f"git -C '{self.wt}' -c credential.helper= push origin HEAD:feat/x", self.main),
        ]:
            with self.subTest(cmd=cmd, cwd=cwd):
                self.assertEqual(self.ask(cmd, cwd), "deny")
        self.assertIsNone(self.ask("git push --dry-run origin feat/x", self.wt))
        self.git(self.main, "branch", "clean")
        self.assertIsNone(self.ask("git push origin clean"))

    def test_main_checkout_is_frozen_only_when_the_project_asks(self):
        self.assertIsNone(self.ask("git checkout --detach feat/x"))
        self.config(protect=True)
        for cmd, cwd in [
            ("git checkout --detach feat/x", self.main),
            ("git switch -c fix/y", self.main),
            (f"cd '{self.main}' && git checkout feat/x -- README.md", self.wt),
            (f"git -C '{self.main}' switch feat/x", self.wt),
            ("git checkout -", self.main),
            ("git checkout -q --detach main", self.main),
        ]:
            with self.subTest(cmd=cmd, cwd=cwd):
                self.assertEqual(self.ask(cmd, cwd), "deny")
        for cmd, cwd in [
            ("git switch main", self.main),  # the way back
            ("git checkout main", self.main),
            ("git checkout -b fix/y", self.wt),
            (f"git -C '{self.wt}' switch --detach main", self.main),
            (f"git worktree add '{self.wt}2' && cd '{self.wt}2' && git checkout -b fix/z", self.main),  # not created yet
            ("git checkout main -q 2>&1; git status", self.main),
            ("git checkout -- .claude/dev-team.json && git status", self.main),  # restoring files keeps the branch
            ("git checkout HEAD -- .claude/dev-team.json", self.main),
            ("git checkout .claude/dev-team.json", self.main),
            ("git show feat/x:README.md", self.main),
            ("git commit --allow-empty -m 'docs: never\ngit checkout feat/x here'", self.main),
        ]:
            with self.subTest(cmd=cmd, cwd=cwd):
                self.assertIsNone(self.ask(cmd, cwd))

    def test_unreadable_target_does_not_break_the_hook(self):
        for cmd in ["cd /no/such/dir && git commit -m x", "git -C \"$UNKNOWN\" push", "git commit -m 'unclosed"]:
            with self.subTest(cmd=cmd):
                res = run(GUARD, {"tool_name": "Bash", "tool_input": {"command": cmd}, "cwd": self.main}, self.main)
                self.assertEqual(res.returncode, 0)
                self.assertNotIn("guard error", res.stderr)


class SessionStartTests(unittest.TestCase):
    def test_no_config_in_repo_suggests_setup(self):
        with tempfile.TemporaryDirectory() as d:
            subprocess.run(["git", "init", "-q"], cwd=d, check=True)
            out = run(SESSION, {"cwd": d}, d).stdout
            self.assertIn("no .claude/dev-team.json", out)

    def test_not_a_project_is_silent(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(run(SESSION, {"cwd": d}, d).stdout.strip(), "")

    def test_drift_reported(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, ".claude"))
            with open(os.path.join(d, ".claude", "dev-team.json"), "w") as fh:
                json.dump(CONFIG, fh)
            with open(os.path.join(d, ".mcp.json"), "w") as fh:
                json.dump({"mcpServers": {"Supabase": {"type": "http", "url": "x"}}}, fh)
            out = run(SESSION, {"cwd": d}, d).stdout
            self.assertIn("tracker=local", out)
            self.assertIn("not in project .mcp.json: figma", out)
            self.assertIn("docs/BACKLOG.md is missing", out)
            self.assertIn("docs/STATUS.md is missing", out)

    def test_release_verify_backlog_size_and_health_reminder(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, ".claude"))
            os.makedirs(os.path.join(d, "docs"))
            with open(os.path.join(d, "docs", "BACKLOG.md"), "w") as fh:
                fh.write("x" * 70_000)
            cfg = dict(CONFIG, environments=[{"name": "vm", "production": True}], tracker={"type": "local"}, commands={})
            path = os.path.join(d, ".claude", "dev-team.json")
            with open(path, "w") as fh:
                json.dump(cfg, fh)
            data = os.path.join(d, ".dev-team-insights")
            with unittest.mock.patch.dict(os.environ, {"HOME": d}):
                out = run(SESSION, {"cwd": d}, d).stdout
                for text in ("release_verify is empty", "BACKLOG.md is 70 KB", "health check has never run", "live.py --project"):
                    self.assertIn(text, out)
                os.makedirs(os.path.join(data, "health", "a"))
                self.assertNotIn("health check", run(SESSION, {"cwd": d}, d).stdout)
                old = time.time() - 5 * 86400
                os.utime(os.path.join(data, "health", "a"), (old, old))
                with open(path, "w") as fh:
                    json.dump(dict(cfg, commands={"release_verify": "./verify.sh"}), fh)
                out = run(SESSION, {"cwd": d}, d).stdout
                self.assertIn("last ran 5 days ago", out)
                self.assertNotIn("release_verify is empty", out)

    def test_v1_config_is_flagged_for_migration(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, ".claude"))
            with open(os.path.join(d, ".claude", "dev-team.json"), "w") as fh:
                json.dump(CONFIG, fh)
            self.assertIn("schema_version is 1, current is 2", run(SESSION, {"cwd": d}, d).stdout)

    def test_v2_reports_undeclared_layers_tooling_and_github_repo(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, ".claude"))
            os.makedirs(os.path.join(d, "infra", "svc"))
            os.makedirs(os.path.join(d, "node_modules", "x"))
            for rel in ["infra/deploy.sh", "infra/svc/app.service", "infra/compose.yaml", "node_modules/x/package.json"]:
                with open(os.path.join(d, rel), "w") as fh:
                    fh.write("x\n")
            cfg = dict(CONFIG, schema_version=2, stack={"pack": "generic", "layers": ["shell"]},
                       tracker={"type": "github", "repo": ""},
                       environments=[{"name": "agent-lab", "kind": "vm", "production": True, "access_patterns": []}])
            with open(os.path.join(d, ".claude", "dev-team.json"), "w") as fh:
                json.dump(cfg, fh)
            out = run(SESSION, {"cwd": d}, d).stdout
            self.assertIn("layers=shell", out)
            self.assertIn("production environments=agent-lab", out)
            self.assertIn("not in stack.layers: docker, linux-host", out)
            self.assertNotIn("node-typescript", out)  # node_modules is skipped
            self.assertIn("docs/TOOLING.md is missing", out)
            self.assertIn("tracker.repo is empty", out)
            self.assertNotIn("schema_version is", out)

    def test_invalid_config_reported(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, ".claude"))
            with open(os.path.join(d, ".claude", "dev-team.json"), "w") as fh:
                fh.write("{ broken")
            self.assertIn("not valid JSON", run(SESSION, {"cwd": d}, d).stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
