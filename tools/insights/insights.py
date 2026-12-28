#!/usr/bin/env python3
"""Mine Claude Code transcripts for dev-team-starter friction, time and cost.

Reads the transcripts Claude Code keeps under ~/.claude/projects/<encoded path>/
(main sessions plus <session>/subagents/) for the given project paths, and writes
redacted tables and a Markdown report. Read-only towards the transcripts.
Standard library only.

Usage:
  python3 -I tools/insights/insights.py --project ~/Dev/Her --project ~/Dev/ragy \
      [--since 2026-12-01] [--out DIR]

Output (default ~/.dev-team-insights/<timestamp>/, outside any repo on purpose,
because even redacted command heads describe private work):
  events.jsonl  one row per friction event (approval prompt, rejection, block...)
  sessions.csv  one row per session: cost, time, approvals, agents
  agents.csv    one row per subagent run: type, tokens, estimated cost, verdict
  report.md     the summary to read first
"""
import argparse
import csv
import glob
import json
import os
import re
import statistics
import subprocess
import sys
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

PLUGIN = "dev-team-starter"
IDLE_CAP_S = 300          # a gap longer than this counts as idle, not work
AGENT_CACHE_S = 290        # an agent's prompt cache lives 5 minutes; a longer step makes the next request write it again
REWRITE_MIN_TOKENS = 40000  # a request that re-writes at least this much of its context (more than it reads) is a cache rewrite
SLOW_RESULT_S = 20        # Edit/Write slower than this, with no hook ask: probable native prompt
FAST_TOOLS = {"Edit", "Write", "NotebookEdit"}
REVIEW_TYPES = {"qa-engineer", "security-reviewer"}
PLANNING_TYPES = {"product-manager", "software-architect", "ux-ui-designer"}
# Price structure per token type, relative to uncached input. Measured, not assumed:
# a least-squares fit of the user's own cost-state records matched sonnet-5-5 exactly
# with these ratios (2026-12-09). Each run fits one scale per model from the cost-state
# records it reads and reports the fit error, so a price change shows up as error.
RATIOS = {"input": 1.0, "output": 5.0, "cache_read": 0.05, "cache_create_5m": 1.25, "cache_create_1h": 2.0}
LARGE_CONTEXT = 250_000   # a lead request above this re-reads a lot on every turn

# Heuristic classes for the lead's tool calls (orchestration is the lead's job;
# investigation and hands-on work are cheaper in an agent with a small context).
ORCH_TOOLS = {"Agent", "Task", "SendMessage", "ListAgents", "AskUserQuestion", "Skill", "TaskStop", "ToolSearch", "Monitor"}
HANDS_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit", "WebSearch", "WebFetch"}
ORCH_BASH = re.compile(
    r"^\s*(?:cd \S+\s*(?:&&|;)\s*)?(?:rtk proxy )?(?:gh (?:pr|issue|run|api)\b|git (?:status|log|fetch|pull|switch|checkout"
    r"|branch|worktree|show --stat|diff --stat|merge|push|rev-parse)\b|ls\b)")
EDIT_BASH = re.compile(r"sed -i|>\s*\S+\.(?:md|py|json|ts|tsx|js|yaml|yml|sh|toml)\b|open\([^)]*['\"]w['\"]|write_text|\.write\(")
PR_CREATE = re.compile(r"\bgh\s+pr\s+create\b")
PR_TITLE = re.compile(r"(?:--title|-t)\s+(?:\"([^\"]*)\"|'([^']*)')")
PR_HEAD = re.compile(r"--head\s+(\S+)")
PR_URL = re.compile(r"/pull/(\d+)")
PR_MERGE = re.compile(r"\bgh\s+pr\s+merge\s+#?(\d+)")
TRIGGER = re.compile(r"\btrigger\s*:", re.I)

SECRET_PATTERNS = [
    (re.compile(r"\b(sk-|ghp_|gho_|ghs_|github_pat_|xox[abprs]-|glpat-)[A-Za-z0-9_\-]+"), r"\1***"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "AKIA***"),
    (re.compile(r"(?i)\bbearer\s+\S+"), "Bearer ***"),
    (re.compile(r"(?i)(https?://)[^/\s:@'\"]+:[^@\s'\"]+@"), r"\1***@"),
    (re.compile(r"(?i)(\w*(?:password|passwd|secret|token|api[_-]?key)\w*)(\s*[=:]\s*)\S+"), r"\1\2***"),
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"), "<email>"),
    # long opaque strings, but not path segments (a match may not start right after / . ~ or a word char)
    (re.compile(r"(?<![\w/.~-])[A-Za-z0-9+/_\-]{40,}"), lambda m: m.group(0) if m.group(0).startswith("/") else "<long-token>"),
]
TMP_PREFIXES = ("/tmp/", "/private/tmp/", "/var/folders/", "$TMPDIR", "${TMPDIR", "\"$TMPDIR")
ISSUE_KEY = re.compile(r"\b(GH-\d+|T-\d+|[A-Z][A-Z0-9]{1,9}-\d+)\b|(?:\bPR\s*#?|#)(\d+)\b")
VERDICT = re.compile(
    r"VERDICT(?:\s+for\s+[^:\n]{1,40})?\s*:\s*\**\s*"
    r"(APPROVED?|CHANGES REQUESTED|REQUEST(?:ED)? CHANGES|BLOCKED|NO-GO|NO GO|GO)\b", re.I)
VERDICT_NORMAL = {"APPROVE": "APPROVED", "REQUEST CHANGES": "CHANGES REQUESTED",
                  "REQUESTED CHANGES": "CHANGES REQUESTED", "NO GO": "NO-GO"}

# Why a review was rejected: the codes of the handoff field `causes` (playbook section 3b), and where a repeated one is fixed.
CAUSES = {
    "missed-requirement": "have the developer check each acceptance criterion and the failure case before the handoff",
    "unclear-brief": "fix the work item card: goal, acceptance, failure case and out of scope",
    "input-variant": "add a shared check of the resolved value, and tests with case, symlink, whitespace and encoding variants",
    "edge-state": "name the failure, cancel, repeat and concurrent cases in the item's failure case",
    "weak-test": "have the developer show each new test failing without the change, with data taken from a real run",
    "stale-docs": "list the documents that describe the changed behavior in the brief",
    "regression": "add a test for the behavior that broke",
    "not-synced": "merge the integration branch before the review",
    "access-gap": "put the denied paths into the acceptance criteria",
    "design-gap": "compare the page with the design in the verify step",
    "other": "read the reports; a repeated reason deserves its own code",
}

HANDBACK = "SubagentHandback"     # in auto mode an agent delivers its report through this tool, not as text
COORDINATOR = "The coordinator sent a message"      # how a resumed agent sees the lead's next message


def parse_verdict(text: str) -> str:
    """The review verdict in an agent's final text, normalized ("" when none)."""
    m = VERDICT.search(text or "")
    if not m:
        return ""
    v = m.group(1).upper()
    return VERDICT_NORMAL.get(v, v)


def verdict_lines(text):
    """[(verdict, item keys named on its line)]: a review of several PRs has one verdict line for each."""
    out = []
    for line in (text or "").splitlines():
        line = line.lstrip("*`#>- \t")
        m = VERDICT.match(line)
        if m:
            out.append((parse_verdict(m.group(0)), issue_keys(line)))
    first = parse_verdict(text)
    return out or ([(first, [])] if first else [])


# ---------------------------------------------------------------- helpers

def redact_text(text):
    """The text with likely secrets and email addresses replaced; line breaks stay."""
    s = str(text or "")
    for pat, rep in SECRET_PATTERNS:
        s = pat.sub(rep, s)
    return s


def redact(text, limit=140):
    s = re.sub(r"\s*\n\s*", " ⏎ ", str(text or "")).strip()
    return redact_text(re.sub(r"[ \t]+", " ", s))[:limit]


def encode_project_path(path):
    """Claude Code's directory name for a project: every non-alphanumeric char -> '-'."""
    return re.sub(r"[^A-Za-z0-9]", "-", os.path.abspath(os.path.expanduser(path)))


def find_transcript_dirs(root, project):
    """The project's own dir plus its .claude/worktrees/* dirs (case-insensitive, macOS)."""
    enc = encode_project_path(project).lower()
    if not os.path.isdir(root):
        return []
    out = []
    for d in sorted(os.listdir(root)):
        dl = d.lower()
        if dl == enc or dl.startswith(enc + "--claude-worktrees-"):
            out.append(os.path.join(root, d))
    return out


def parse_ts(value):
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


def iter_records(path):
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            if isinstance(rec, dict):
                yield rec


def content_text(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(c.get("text", "") for c in content if isinstance(c, dict) and c.get("type") == "text")
    return ""


def short_type(agent_type):
    return (agent_type or "?").split(":", 1)[-1]


def hook_source(reason):
    if reason.startswith(f"[{PLUGIN}]"):
        return "plugin-guard"
    if reason.startswith("Destructive command"):
        return "global-destructive-guard"
    return "other-hook"


def reason_code(reason):
    r = reason
    if r.startswith(f"[{PLUGIN}]"):
        r = r[len(PLUGIN) + 2:].strip()
    elif r.startswith("Destructive command"):
        return "destructive-command pattern"
    r = re.split(r" \(|\. ", r, maxsplit=1)[0]
    return r[:90]


def rm_targets(cmd):
    targets = []
    for m in re.finditer(r"\brm\s+((?:-\w+\s+)+)([^;&|\n]+)", cmd):
        if "r" in m.group(1).lower():
            targets += [t for t in m.group(2).split() if not t.startswith("-") and t not in ("2>/dev/null", "||", "true")]
    return targets


CATEGORY_RULES = [
    ("gh pr review/comment", r"\bgh\s+pr\s+(review|comment)\b"),
    ("gh pr create", r"\bgh\s+pr\s+create\b"),
    ("gh pr merge", r"\bgh\s+pr\s+merge\b"),
    ("git push --delete", r"\bgit\b[^;&|\n]*\bpush\b[^;&|\n]*(--delete|\s:\S)"),
    ("git push", r"\bgit\b[^;&|\n]*\bpush\b"),
    ("git merge", r"\bgit\b[^;&|\n]*\bmerge\b"),
    ("git commit", r"\bgit\b[^;&|\n]*\bcommit\b"),
    ("git reset --hard / clean -f", r"\bgit\s+(reset\s+--hard|clean\s+-\w*f)"),
    ("remote/VM shell", r"\b(limactl|ssh|docker\s+exec|kubectl)\b"),
    ("heredoc script", r"<<-?\s*['\"]?\w+"),
]


def command_category(tool, tool_input):
    if tool != "Bash":
        return f"tool:{tool}"
    cmd = str(tool_input.get("command", ""))
    targets = rm_targets(cmd)
    if targets and all(t.startswith(TMP_PREFIXES) for t in targets):
        return "rm -r of temp dirs"
    for name, pat in CATEGORY_RULES:
        if re.search(pat, cmd):
            return name
    if targets:
        return "rm -r (non-temp)"
    rest = re.sub(r"^(?:\s*cd\s+\S+\s*(?:&&|;)\s*)+", "", cmd.strip())
    rest = re.sub(r"""^(?:\w+=(?:'[^']*'|"[^"]*"|[^\s'";]*)(?:\s*(?:&&|;)\s*|\s+))+""", "", rest)
    words = [w for w in re.split(r"\s+", rest) if w and "=" not in w and w not in ("rtk", "proxy", "&&", "sudo")]
    # A quoted or multi-line command can start with a piece of its own data: keep only what looks like a command name.
    return f"other:{words[0]}" if words and re.fullmatch(r"[\w./-]{1,60}", words[0], re.A) else "other"


def classify_result(text, is_error):
    t = text or ""
    if "doesn't want to proceed" in t or "The tool use was rejected" in t:
        return "rejected"
    if "denied by a built-in Claude Code safety check" in t:
        return "builtin-denied"
    if t.startswith("<tool_use_error>Blocked"):
        return "harness-blocked"
    return "error" if is_error else "ok"


def classify_hook(att):
    """Return (decision, reason) for a PreToolUse hook that asked or denied, else None."""
    if att.get("hookEvent") != "PreToolUse":
        return None
    raw = att.get("stdout") or ""
    try:
        j = json.loads(raw) if raw.strip().startswith("{") else {}
    except ValueError:
        j = {}
    h = j.get("hookSpecificOutput") or {}
    decision = h.get("permissionDecision") or {"block": "deny"}.get(j.get("decision"))
    reason = h.get("permissionDecisionReason") or j.get("reason") or ""
    if "block" in str(att.get("type", "")) and not decision:
        decision, reason = "deny", reason or str(att.get("stderr") or att.get("content") or "")
    if decision not in ("ask", "deny"):
        return None
    return decision, reason


def issue_keys(*texts):
    """Item keys from the first text that has any; tracker keys (GH-5) before PR numbers (#12)."""
    for t in texts:
        named, numbered = [], []
        for m in ISSUE_KEY.finditer(t or ""):
            bucket, k = (named, m.group(1)) if m.group(1) else (numbered, f"#{m.group(2)}")
            if k not in bucket:
                bucket.append(k)
        if named or numbered:
            return named + numbered
    return []


def pct(values, q):
    if not values:
        return 0.0
    s = sorted(values)
    return s[min(len(s) - 1, int(round(q * (len(s) - 1))))]


# ---------------------------------------------------------------- cost model

def weighted(tok):
    return sum(RATIOS[k] * (tok.get(k) or 0) for k in RATIOS)


def usage_tokens(u):
    """Token counts from a cost-state modelUsage entry, in RATIOS keys."""
    return {"input": u.get("inputTokens") or 0, "output": u.get("outputTokens") or 0,
            "cache_read": u.get("cacheReadInputTokens") or 0,
            "cache_create_5m": u.get("cacheCreationEphemeral5mInputTokens", u.get("cacheCreationInputTokens")) or 0,
            "cache_create_1h": u.get("cacheCreationEphemeral1hInputTokens") or 0}


def fit_rates(cost_states):
    """One price scale per model (USD per weighted token) fitted to the cost-state records."""
    points = defaultdict(list)
    for cs in cost_states:
        for model, u in ((cs or {}).get("modelUsage") or {}).items():
            z, y = weighted(usage_tokens(u)), u.get("costUSD") or 0.0
            if z > 0 and y > 0:
                points[model].append((z, y))
    rates = {}
    for model, pts in points.items():
        k = sum(z * y for z, y in pts) / sum(z * z for z, _ in pts)
        errs = sorted(abs(k * z - y) / y for z, y in pts if y >= 0.05) or [0.0]
        rates[model] = {"per_unit": k, "n": len(pts), "max_err": errs[-1], "median_err": errs[len(errs) // 2]}
    return rates


def actor_cost(tokens_by_model, rates):
    """Estimated USD for one actor from its own tokens; None when a model it used has no fitted price."""
    total = 0.0
    for model, tok in tokens_by_model.items():
        z = weighted(tok)
        if not z:
            continue
        if model not in rates:
            return None
        total += rates[model]["per_unit"] * z
    return total


def rewrite_cost(rewrites, rates):
    """Estimated USD of cache rewrites (the write price of the re-written context); None if a model has no price."""
    total = 0.0
    for r in rewrites:
        if r["model"] not in rates:
            return None
        units = RATIOS["cache_create_1h"] * r["tokens_1h"] + RATIOS["cache_create_5m"] * (r["tokens"] - r["tokens_1h"])
        total += rates[r["model"]]["per_unit"] * units
    return total


def main_effort(efforts):
    """The effort level most requests used ("" when the transcript does not record it)."""
    return efforts.most_common(1)[0][0] if efforts else ""


def parallelism(agents):
    """Per session: the most agent runs at once, and the share of agent time spent while another agent also ran."""
    by_session = defaultdict(list)
    for a in agents:
        st, en = parse_ts(a.get("start")), parse_ts(a.get("end"))
        if st and en and en > st:
            by_session[a["session"]].append((st, en))
    out = {}
    for sess, runs in by_session.items():
        points = sorted([(st, 1) for st, _ in runs] + [(en, -1) for _, en in runs], key=lambda x: (x[0], x[1]))
        running, peak, overlap, prev = 0, 0, 0.0, None
        for t, d in points:
            if prev is not None and running >= 2:
                overlap += running * (t - prev).total_seconds()
            running += d
            peak = max(peak, running)
            prev = t
        total = sum((en - st).total_seconds() for st, en in runs)
        out[sess] = {"max_parallel": peak, "parallel_share": overlap / total if total else 0.0}
    return out


def first_pass_share(items):
    """Share of reviewed items that every reviewer (QA, security) approved in their first round."""
    first = [set(i["first_verdicts"].values()) for i in items if i["first_verdicts"]]
    return round(sum(v == {"APPROVED"} for v in first) / len(first), 3) if first else None


def gh_json(args, cwd):
    """Run a read-only gh command in a project directory and parse its JSON (None on any failure)."""
    try:
        out = subprocess.run(["gh", *args], cwd=cwd, capture_output=True, text=True, timeout=60, check=True).stdout
        return json.loads(out)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


REVERT_TITLE = re.compile(r"^\s*Revert\b", re.I)
NOT_CODE = re.compile(r"(?:^|/)(?:docs?|tests?|e2e|__tests__)/|\.(?:md|txt|lock)$|(?:^|/)[^/]*\.(?:test|spec|e2e)\.[^/]+$", re.I)
HUB_FILE_MIN_PRS = 4      # a code file changed by this many merged PRs in the window is shared, not evidence of rework


def rework_files(pr, hubs):
    """Code files of a PR that can show rework: not docs or tests, not shared hub files."""
    return {f.get("path") for f in pr.get("files") or []
            if f.get("path") and not NOT_CODE.search(f["path"]) and f["path"] not in hubs}


FIX_TITLE = re.compile(r"^\s*fix(?:\([^)]*\))?!?:", re.I)


def never_started(cwd, repo, run_id, gh=gh_json):
    """True when no job of a CI run ever ran a step (e.g. billing or spending limit)."""
    jobs = (gh(["api", f"repos/{repo.get('nameWithOwner')}/actions/runs/{run_id}/jobs"], cwd) or {}).get("jobs") or []
    return bool(jobs) and not any(j.get("steps") for j in jobs)


def ci_state(checks, cwd, repo, gh=gh_json):
    """The CI of a merged PR: green, red, not started, pending or none."""
    state = {(c.get("conclusion") or c.get("state") or "PENDING").upper(): c for c in checks or []}
    if not state:
        return "none"
    if not set(state) <= {"SUCCESS", "SKIPPED", "NEUTRAL", "PENDING", "EXPECTED"}:
        failed = [c for c in checks if (c.get("conclusion") or c.get("state") or "").upper() not in ("SUCCESS", "SKIPPED", "NEUTRAL", "", "PENDING", "EXPECTED")]
        ids = [re.search(r"/runs/(\d+)", c.get("detailsUrl") or "") for c in failed]
        return "not started" if all(ids) and all(never_started(cwd, repo, i, gh) for i in {m.group(1) for m in ids}) else "red"
    return "green" if set(state) <= {"SUCCESS", "SKIPPED", "NEUTRAL"} else "pending"


def merged_prs(project, since, gh=gh_json, rework_days=7):
    """The PRs merged since then, oldest first, each with its CI state and the PRs it repairs: earlier ones, merged at most
    `rework_days` before, whose code files this `fix` PR touches again. None when GitHub cannot be read."""
    def read(args):
        """A second try: the list of a busy repository is a heavy query that GitHub sometimes drops."""
        first = gh(args, cwd)
        return gh(args, cwd) if first is None else first

    cwd = os.path.abspath(os.path.expanduser(project))
    repo = read(["repo", "view", "--json", "nameWithOwner,defaultBranchRef"])
    prs = read(["pr", "list", "--state", "merged", "--limit", "300", "--search", f"merged:>={since:%Y-%m-%d}",
                "--json", "number,title,mergedAt,files,statusCheckRollup"]) if repo else None
    if prs is None:
        return None
    prs = sorted((p for p in prs if parse_ts(p.get("mergedAt"))), key=lambda p: parse_ts(p["mergedAt"]))
    touches = Counter(f.get("path") for p in prs for f in p.get("files") or [])
    hubs = {f for f, n in touches.items() if n >= HUB_FILE_MIN_PRS}
    with ThreadPoolExecutor(8) as pool:
        states = list(pool.map(lambda p: ci_state(p.get("statusCheckRollup"), cwd, repo, gh), prs))
    out = []
    for p, ci in zip(prs, states):
        at, files = parse_ts(p["mergedAt"]), rework_files(p, hubs)
        repairs = [q["number"] for q in prs if q["number"] != p["number"] and FIX_TITLE.search(p.get("title") or "")
                   and at - timedelta(days=rework_days) <= parse_ts(q["mergedAt"]) < at and files & rework_files(q, hubs)]
        out.append({"project": os.path.basename(cwd), "number": p["number"], "title": p.get("title") or "", "merged": at,
                    "ci": ci, "repairs": repairs})
    return out


def github_quality(projects, since, gh=gh_json, rework_days=7):
    """Quality after merge, from GitHub (read-only): reverted PRs, PRs followed by a fix on the same files,
    and failing CI runs on the default branch. Missing repos or access are skipped and listed."""
    merged_total, reverted, reworked, base, ci_done, ci_failed, ci_not_started, skipped = 0, 0, 0, 0, 0, 0, 0, []
    since_s = (since or datetime(1970, 1, 1, tzinfo=timezone.utc)).strftime("%Y-%m-%d")
    for proj in projects:
        cwd = os.path.abspath(os.path.expanduser(proj))
        repo = gh(["repo", "view", "--json", "nameWithOwner,defaultBranchRef"], cwd)
        if not repo:
            skipped.append(os.path.basename(cwd))
            continue
        branch = (repo.get("defaultBranchRef") or {}).get("name") or "main"
        prs = gh(["pr", "list", "--state", "merged", "--limit", "300", "--search", f"merged:>={since_s}",
                  "--json", "number,title,mergedAt,files"], cwd) or []
        prs = sorted((p for p in prs if parse_ts(p.get("mergedAt"))), key=lambda p: parse_ts(p["mergedAt"]))
        merged_total += len(prs)
        normal = [p for p in prs if not REVERT_TITLE.search(p.get("title") or "")]
        base += len(normal)
        reverts = [p for p in prs if REVERT_TITLE.search(p.get("title") or "")]
        touches = Counter(f.get("path") for p in prs for f in p.get("files") or [])
        hubs = {f for f, n in touches.items() if n >= HUB_FILE_MIN_PRS}
        for p in normal:
            title, files = p.get("title") or "", rework_files(p, hubs)
            t0 = parse_ts(p["mergedAt"])
            if any(title in (r.get("title") or "") for r in reverts):
                reverted += 1
                continue
            for q in prs:
                tq = parse_ts(q["mergedAt"])
                if q is not p and FIX_TITLE.search(q.get("title") or "") and t0 < tq <= t0 + timedelta(days=rework_days) \
                        and files & rework_files(q, hubs):
                    reworked += 1
                    break
        runs = gh(["run", "list", "--branch", branch, "--event", "push", "--limit", "200",
                   "--json", "databaseId,conclusion,createdAt"], cwd) or []
        for r in runs:
            if parse_ts(r.get("createdAt")) and parse_ts(r["createdAt"]) >= parse_ts(since_s + "T00:00:00Z") \
                    and r.get("conclusion") in ("success", "failure"):
                if r["conclusion"] == "failure" and r.get("databaseId"):
                    if never_started(cwd, repo, r["databaseId"], gh):
                        ci_not_started += 1        # not a code failure
                        continue
                ci_done += 1
                ci_failed += r["conclusion"] == "failure"
    return {"Q_merged_prs": merged_total,
            "Q2_revert_share": round(reverted / base, 3) if base else None,
            "Q3_rework_share": round(reworked / base, 3) if base else None,
            "Q4_main_ci_failure_share": round(ci_failed / ci_done, 3) if ci_done else None,
            "Q4_ci_runs_not_started": ci_not_started,
            "Q_github_skipped": skipped}


PART_KEY = re.compile(r"\b([A-Z][A-Z0-9]{0,9}-\d+)[a-z]\b")            # T-65a is a part of T-65
KEY_ALIAS = re.compile(r"\b([A-Z][A-Z0-9]{0,9}-\d+) \((GH-\d+)\)")       # a backlog row such as `V2-4 (GH-44)`
MERGE_NUMBER = re.compile(r"\(#(\d+)\)\s*$|^Merge pull request #(\d+) ")
DOCS_COMMIT = re.compile(r"^\s*docs(?:\(([^)]*)\))?!?:", re.I)


def integration_subjects(project, since):
    """[(time, commit subject)] of the integration branch, from the local git log; a `<name>/integration` branch counts too."""
    cwd = os.path.abspath(os.path.expanduser(project))
    try:
        with open(os.path.join(cwd, ".claude", "dev-team.json"), encoding="utf-8") as fh:
            branch = (json.load(fh).get("branches") or {}).get("integration") or "main"
    except (OSError, ValueError, AttributeError):
        branch = "main"

    def git(*args):
        try:
            res = subprocess.run(["git", "-C", cwd, *args], capture_output=True, text=True, timeout=20)
        except (OSError, subprocess.SubprocessError):
            return ""
        return res.stdout if res.returncode == 0 else ""

    names = git("for-each-ref", "--format=%(refname:short)", "refs/heads", "refs/remotes/origin").split()
    refs = [r for r in names if r in (branch, f"origin/{branch}") or r.endswith("/integration")]
    lines = git("log", *refs, f"--since={since.isoformat()}", "--format=%cI%x09%s").splitlines() if refs else []
    return [(parse_ts(when), subject) for when, _, subject in (line.partition("\t") for line in lines) if parse_ts(when)]


def backlog_aliases(project):
    try:
        with open(os.path.join(os.path.abspath(os.path.expanduser(project)), "docs", "BACKLOG.md"), encoding="utf-8", errors="replace") as fh:
            return KEY_ALIAS.findall(fh.read())
    except OSError:
        return []


def item_aliases(project, since):
    """{other name: item keys}: a PR number from the subject of its merge commit, and the second key of a backlog row."""
    out = {b: [a] for a, b in backlog_aliases(project)}
    for _, subject in integration_subjects(project, since):
        number = MERGE_NUMBER.search(subject)
        keys = [k for k in issue_keys(PART_KEY.sub(r"\1", subject)) if not k.startswith("#")]
        if number and keys:
            out["#" + (number.group(1) or number.group(2))] = keys
    return out


def git_merged_items(project, since):
    """{item key: time} for items whose work reached the integration branch, also without `gh pr merge`.

    A docs commit counts only when the item is its scope (`docs(T-7): ...`), because planning commits name many items.
    """
    out = {}
    for ts, subject in integration_subjects(project, since):
        docs = DOCS_COMMIT.match(subject)
        for k in issue_keys(PART_KEY.sub(r"\1", (docs.group(1) or "") if docs else subject)):
            if not k.startswith("#") and (k not in out or ts < out[k]):
                out[k] = ts
    for a, b in backlog_aliases(project):
        if a in out or b in out:
            out[a] = out[b] = min(t for t in (out.get(a), out.get(b)) if t)
    return out


def add_git_merges(sessions, projects, since):
    """Count an item as merged when git shows it, also without a `gh pr merge` in the transcripts."""
    first = {}
    for s in sessions:
        first.setdefault(s["project"], s)
    for project in projects:
        name = os.path.basename(os.path.abspath(os.path.expanduser(project)))
        if name in first:
            for item, ts in git_merged_items(project, since).items():
                first[name]["_prs_merged"].setdefault(item, ts)


def classify_call(name, inp):
    if name in ORCH_TOOLS:
        return "orchestrate"
    if name in HANDS_TOOLS or str(name).startswith(("mcp__claude_ai_Google", "mcp__context7")):
        return "hands-on"
    if name == "Read":
        return "read"
    if name == "Bash":
        cmd = str(inp.get("command") or "")
        if EDIT_BASH.search(cmd):
            return "hands-on"
        return "orchestrate" if ORCH_BASH.search(cmd) else "investigate"
    return "other"


def canonical_item(keys, pr_keys):
    """One item id per work item: a tracker key wins; a PR number maps to the key in its title."""
    for k in keys:
        if not k.startswith("#"):
            return k
    for k in keys:
        if pr_keys.get(k):
            return pr_keys[k][0]
    return keys[0] if keys else ""


def plugin_history(repo):
    """[(commit time, version, short sha)] of the plugin repo, oldest first; [] when git is unavailable."""
    try:
        out = subprocess.run(["git", "-C", repo, "log", "--format=%h %cI"], capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return []
    hist = []
    for line in out.stdout.splitlines():
        sha, _, when = line.partition(" ")
        try:
            raw = subprocess.run(["git", "-C", repo, "show", f"{sha}:.claude-plugin/plugin.json"],
                                 capture_output=True, text=True, timeout=20).stdout
            version = json.loads(raw).get("version", "?")
        except (OSError, subprocess.SubprocessError, ValueError):
            version = "?"
        ts = parse_ts(when)
        if ts:
            hist.append((ts, version, sha))
    return sorted(hist)


def version_at(history, ts):
    if not history or not ts:
        return "unknown"
    found = None
    for when, version, sha in history:
        if when <= ts:
            found = f"{version} ({sha})"
    return found or "before git history"


# ---------------------------------------------------------------- per file

def analyze_file(path, project, session_id, actor, agent_id=""):
    """Parse one transcript file (main session or one subagent)."""
    uses, results, hooks = {}, {}, {}
    tokens = defaultdict(Counter)
    seen_msg = set()
    first = last = prev = None
    active = 0.0
    spawns, skills, questions, waiting = [], [], [], {}
    interrupts, api_errors, compactions, tool_errors = [], 0, 0, 0
    modes = Counter()
    cost = None
    reports, handbacks = [], {}   # the agent's reports, one per round; handback calls that have no result yet
    last_text, reported, prev_type = "", False, ""
    usage_log = []                # (time, model, tokens) of every request, for the cost of one day
    contexts = []                 # tokens in context per model request (input + cache read + cache write)
    cache_rewrites = []           # requests that re-wrote the context after the prompt cache expired
    last_trigger, prev_req = "user", None
    efforts = Counter()           # effort level sent with each API request
    call_classes = Counter()
    result_text = {}              # tool_use_id -> first 600 chars, only for gh pr create/merge

    for rec in iter_records(path):
        ts = parse_ts(rec.get("timestamp"))
        if ts:
            if prev:
                active += min(max((ts - prev).total_seconds(), 0.0), IDLE_CAP_S)
            prev = ts
            first = first or ts
            last = ts
        rtype = rec.get("type")
        if rec.get("permissionMode"):
            modes[rec["permissionMode"]] += 1
        msg = rec.get("message") if isinstance(rec.get("message"), dict) else {}

        if rtype == "api-request-blob":
            eff = (msg.get("output_config") or {}).get("effort") if isinstance(msg.get("output_config"), dict) else None
            if eff:
                efforts[str(eff)] += 1
        elif rtype == "assistant":
            mid = msg.get("id")
            usage = msg.get("usage")
            if usage and mid not in seen_msg:
                seen_msg.add(mid)
                c = Counter()
                usage_log.append((ts, msg.get("model") or "?", c))
                cw = usage.get("cache_creation_input_tokens") or 0
                split = usage.get("cache_creation") if isinstance(usage.get("cache_creation"), dict) else {}
                w1h = split.get("ephemeral_1h_input_tokens") or 0
                c["input"] += usage.get("input_tokens") or 0
                c["output"] += usage.get("output_tokens") or 0
                c["cache_read"] += usage.get("cache_read_input_tokens") or 0
                c["cache_create_1h"] += w1h
                c["cache_create_5m"] += max(cw - w1h, 0)
                tokens[msg.get("model") or "?"].update(c)
                if contexts and cw >= REWRITE_MIN_TOKENS and cw > (usage.get("cache_read_input_tokens") or 0):
                    cache_rewrites.append({"ts": ts, "model": msg.get("model") or "?", "tokens": cw, "tokens_1h": w1h,
                                           "idle_s": (ts - prev_req).total_seconds() if ts and prev_req else None,
                                           "after": last_trigger})
                contexts.append((usage.get("input_tokens") or 0) + (usage.get("cache_read_input_tokens") or 0) + cw)
                prev_req = ts or prev_req
            for item in msg.get("content") or []:
                if not isinstance(item, dict):
                    continue
                if item.get("type") == "text" and item.get("text") and (parse_verdict(item["text"]) or not parse_verdict(last_text)):
                    last_text = item["text"]          # a closing remark does not replace a report with a verdict
                if item.get("type") != "tool_use":
                    continue
                name, inp = item.get("name"), item.get("input") or {}
                uses[item.get("id")] = (name, inp, ts)
                if name == HANDBACK:
                    handbacks[item.get("id")] = str(inp.get("message") or "")
                call_classes[classify_call(name, inp)] += 1
                if name in ("Agent", "Task"):
                    spawns.append({"tool_use_id": item.get("id"), "type": inp.get("subagent_type") or "general-purpose",
                                   "description": inp.get("description") or "", "ts": ts,
                                   "model_requested": inp.get("model") or "",
                                   "keys": issue_keys(inp.get("description"), str(inp.get("prompt") or "")[:600])})
                elif name == "Skill":
                    skills.append(str(inp.get("skill") or ""))
                elif name == "AskUserQuestion":
                    questions.append((item.get("id"), [q.get("header", "") for q in inp.get("questions") or [] if isinstance(q, dict)]))

        elif rtype == "user":
            content = msg.get("content")
            if isinstance(content, str) and "[Request interrupted by user" in content:
                interrupts.append(ts)
            flat = content if isinstance(content, str) else " ".join(
                str(i.get("text") or "") for i in content or [] if isinstance(i, dict) and i.get("type") == "text")
            if flat.startswith(COORDINATOR) and (reported or prev_type == "assistant"):
                if last_text and not reported:
                    reports.append((prev, last_text))
                last_text, reported = "", False
            if "<task-notification" in flat:
                last_trigger = "agent_finished"
            elif isinstance(content, list) and any(isinstance(i, dict) and i.get("type") == "tool_result" for i in content):
                last_trigger = "tool_result"
            elif flat.strip():
                last_trigger = "user"
            for item in content if isinstance(content, list) else []:
                if not isinstance(item, dict):
                    continue
                if item.get("type") == "text" and "[Request interrupted by user" in (item.get("text") or ""):
                    interrupts.append(ts)
                if item.get("type") == "tool_result":
                    text = content_text(item.get("content"))
                    report = handbacks.pop(item.get("tool_use_id"), None)
                    if report is not None and '"success":false' not in text:      # a hook can block the delivery
                        reports.append((ts, report))
                        reported = True
                    cls = classify_result(text, bool(item.get("is_error")))
                    results[item.get("tool_use_id")] = (ts, cls)
                    use = uses.get(item.get("tool_use_id"))
                    if use and use[0] == "Bash" and re.search(r"\bgh\s+pr\s+(?:create|merge)\b", str(use[1].get("command") or "")):
                        result_text[item.get("tool_use_id")] = text[:600]
                    if cls != "ok":
                        tool_errors += 1

        elif rtype == "attachment":
            att = rec.get("attachment") or {}
            hk = classify_hook(att)
            if hk and att.get("toolUseID"):
                hooks[att["toolUseID"]] = (hk[0], hk[1], ts)
            if att.get("type") == "agent_ask_notice":
                for line in att.get("lines") or []:
                    m = re.search(r"Agent (\w+) is waiting for permission to use (\w+)", line)
                    if m and m.group(1) not in waiting:
                        waiting[m.group(1)] = (m.group(2), ts)

        elif rtype == "system":
            if rec.get("subtype") == "api_error":
                api_errors += 1
            elif rec.get("subtype") == "compact_boundary":
                compactions += 1

        elif rtype == "cost-state":
            if cost is None or (rec.get("totalCostUSD") or 0) >= (cost.get("totalCostUSD") or 0):
                cost = rec

        if rtype in ("assistant", "user"):
            prev_type = rtype

    if not reported:                                      # the last round: a call cut off before its result, or plain text
        reports += [(last, r) for r in list(handbacks.values())[-1:] or ([last_text] if last_text else [])]
    verdict_log = [(when.isoformat() if when else "", lines) for when, r in reports if (lines := verdict_lines(r))]
    verdicts = [lines[0][0] for _, lines in verdict_log]
    rejections = [(when.isoformat(), redact_text(r)) for when, r in reports if when and any(v not in ("APPROVED", "GO") for v, _ in verdict_lines(r))]

    # ---- friction events
    base = {"project": project, "session": session_id, "actor": actor, "agent_id": agent_id}
    events = []

    def wait_between(tid, start):
        r = results.get(tid)
        if r and r[0] and start:
            return round((r[0] - start).total_seconds(), 1)
        return None

    for tid, (decision, reason, hts) in hooks.items():
        name, inp, uts = uses.get(tid, ("?", {}, None))
        res = results.get(tid)
        outcome = "no-result" if not res else {"ok": "ran", "error": "ran-with-error"}.get(res[1], res[1])
        events.append({**base, "ts": (hts or uts).isoformat() if (hts or uts) else "", "kind": f"hook_{decision}",
                       "source": hook_source(reason), "reason_code": reason_code(reason), "tool": name,
                       "category": command_category(name, inp), "command": redact(inp.get("command") or inp.get("file_path") or ""),
                       "outcome": outcome, "wait_s": wait_between(tid, uts or hts)})

    question_ids = {qid for qid, _ in questions}
    for tid, (rts, cls) in results.items():
        if tid in hooks or tid in question_ids:
            continue
        name, inp, uts = uses.get(tid, ("?", {}, None))
        kind = {"rejected": "user_rejected", "builtin-denied": "builtin_denied", "harness-blocked": "harness_blocked"}.get(cls)
        if not kind and name in FAST_TOOLS and cls in ("ok",):
            w = wait_between(tid, uts)
            if w is not None and w > SLOW_RESULT_S:
                kind = "probable_native_prompt"
        if kind:
            events.append({**base, "ts": (rts or uts).isoformat() if (rts or uts) else "", "kind": kind, "source": "claude-code",
                           "reason_code": "", "tool": name, "category": command_category(name, inp),
                           "command": redact(inp.get("command") or inp.get("file_path") or ""),
                           "outcome": cls, "wait_s": wait_between(tid, uts)})

    for qid, headers in questions:
        _, _, uts = uses.get(qid, ("?", {}, None))
        res = results.get(qid)
        events.append({**base, "ts": uts.isoformat() if uts else "", "kind": "ask_user", "source": "agent",
                       "reason_code": " | ".join(redact(h, 40) for h in headers), "tool": "AskUserQuestion",
                       "category": "question", "command": "", "outcome": res[1] if res else "no-result",
                       "wait_s": wait_between(qid, uts)})

    for aid, (tool, wts) in waiting.items():
        events.append({**base, "ts": wts.isoformat() if wts else "", "kind": "agent_waiting_permission", "source": "claude-code",
                       "reason_code": "", "tool": tool, "category": f"agent {aid}", "command": "", "outcome": "", "wait_s": None})

    for its in interrupts:
        events.append({**base, "ts": its.isoformat() if its else "", "kind": "interrupt", "source": "user",
                       "reason_code": "", "tool": "", "category": "", "command": "", "outcome": "", "wait_s": None})

    # ---- pull requests opened (number -> item keys from title/branch) and merged (number -> time)
    prs_created, prs_merged = {}, {}
    for tid, text in result_text.items():
        name, inp, uts = uses.get(tid, ("?", {}, None))
        cmd = str(inp.get("command") or "")
        if results.get(tid, (None, ""))[1] != "ok":
            continue
        if PR_CREATE.search(cmd):
            m = PR_URL.search(text)
            if m:
                t = PR_TITLE.search(cmd)
                h = PR_HEAD.search(cmd)
                keys = [k for k in issue_keys((t.group(1) or t.group(2)) if t else "", h.group(1) if h else "") if not k.startswith("#")]
                prs_created[f"#{m.group(1)}"] = keys
        m = PR_MERGE.search(cmd)
        if m:
            prs_merged[f"#{m.group(1)}"] = results[tid][0]

    return {
        "path": path, "project": project, "session": session_id, "actor": actor, "agent_id": agent_id,
        "first": first, "last": last, "active_s": active, "tokens": tokens, "events": events,
        "spawns": spawns, "skills": skills, "tool_calls": len(uses), "tool_errors": tool_errors,
        "api_errors": api_errors, "compactions": compactions, "cache_rewrites": cache_rewrites, "efforts": efforts, "modes": modes, "cost": cost,
        "rounds": max(len(reports), 1), "verdicts": verdicts, "verdict": verdicts[-1] if verdicts else "", "verdict_log": verdict_log, "usage_log": usage_log,
        "rejections": rejections,
        "contexts": contexts, "call_classes": call_classes, "prs_created": prs_created, "prs_merged": prs_merged,
    }


# ---------------------------------------------------------------- collection

def collect(projects, root, since=None, plugin_repo=None):
    """Returns (sessions, agents, events, missing, rates)."""
    raw, missing = [], []
    for project in projects:
        pname = os.path.basename(os.path.abspath(os.path.expanduser(project)).rstrip("/"))
        dirs = find_transcript_dirs(root, project)
        if not dirs:
            missing.append(project)
            continue
        for d in dirs:
            for main_path in sorted(glob.glob(os.path.join(d, "*.jsonl"))):
                sid = os.path.basename(main_path)[:-len(".jsonl")]
                main = analyze_file(main_path, pname, sid, "main")
                if since and main["last"] and main["last"] < since:
                    continue
                subs = []
                for apath in sorted(glob.glob(os.path.join(d, sid, "subagents", "agent-*.jsonl"))):
                    aid = os.path.basename(apath)[len("agent-"):-len(".jsonl")]
                    meta = {}
                    mpath = apath[:-len(".jsonl")] + ".meta.json"
                    if os.path.exists(mpath):
                        try:
                            with open(mpath, encoding="utf-8") as fh:
                                meta = json.load(fh)
                        except ValueError:
                            meta = {}
                    a = analyze_file(apath, pname, sid, short_type(meta.get("agentType")), aid)
                    a["meta"] = meta
                    subs.append(a)
                raw.append((main, subs))
    # Prices are fitted from every session in the run before any cost is computed.
    rates = fit_rates([m["cost"] for m, _ in raw if m["cost"]])
    history = plugin_history(plugin_repo) if plugin_repo else []
    sessions, agents, events = [], [], []
    for main, subs in raw:
        sess, arows = summarize_session(main, subs, rates, history)
        sessions.append(sess)
        agents += arows
        events += main["events"]
        for a in subs:
            events += a["events"]
    return sessions, agents, events, missing, rates


def summarize_session(main, subs, rates, history=()):
    cost = main["cost"] or {}
    model_cost = {m: (u or {}).get("costUSD") or 0.0 for m, u in (cost.get("modelUsage") or {}).items()}
    prs_created, prs_merged = {}, {}
    for actor in [main] + subs:
        prs_created.update(actor["prs_created"])
        prs_merged.update(actor["prs_merged"])
    verdict_by_spawn = {a["meta"].get("toolUseId"): a["verdict"] for a in subs if a.get("meta")}
    spawn_by_id = {s["tool_use_id"]: s for s in main["spawns"]}

    arows, agent_costs = [], []
    for a in subs:
        meta = a.get("meta") or {}
        est = actor_cost(a["tokens"], rates)
        agent_costs.append(est)
        tok = Counter()
        for c in a["tokens"].values():
            tok.update(c)
        spawn = spawn_by_id.get(meta.get("toolUseId")) or {}
        desc = meta.get("description") or spawn.get("description") or ""
        keys = spawn.get("keys") or issue_keys(desc)
        arows.append({
            "project": a["project"], "session": a["session"][:8], "agent_id": a["agent_id"], "type": a["actor"],
            "description": redact(desc, 80), "item": canonical_item(keys, prs_created), "issue_keys": " ".join(keys),
            "model": meta.get("model") or ",".join(a["tokens"].keys()), "model_requested": spawn.get("model_requested", ""),
            "trigger_named": bool(TRIGGER.search(desc)), "background": meta.get("requestShape") == "background",
            "worktree": bool(meta.get("worktreePath")), "start": a["first"].isoformat() if a["first"] else "",
            "end": a["last"].isoformat() if a["last"] else "", "effort": main_effort(a["efforts"]),
            "active_min": round(a["active_s"] / 60, 1), "input": tok["input"], "output": tok["output"],
            "cache_read": tok["cache_read"], "cache_create": tok["cache_create_5m"] + tok["cache_create_1h"],
            "first_context": a["contexts"][0] if a["contexts"] else 0,
            "model_used": max(a["tokens"], key=lambda m: a["tokens"][m]["output"], default=""),
            "slow_step_rewrites": sum((r["idle_s"] or 0) >= AGENT_CACHE_S for r in a["cache_rewrites"]),
            "est_cost_usd": round(est, 3) if est is not None else None,
            "tool_calls": a["tool_calls"], "tool_errors": a["tool_errors"],
            "hook_asks": sum(1 for e in a["events"] if e["kind"] == "hook_ask"), "verdict": a["verdict"],
            "verdicts": a["verdicts"], "_verdict_log": a["verdict_log"], "_usage": a["usage_log"], "rounds": a["rounds"],
            "_rejections": a["rejections"],
            "finished": meta.get("finished"),
        })

    lead_cost = actor_cost(main["tokens"], rates)
    agents_cost = sum(c for c in agent_costs if c is not None) if all(c is not None for c in agent_costs) else None
    # cost-state is a snapshot: when the transcripts hold more tokens than it counted, the session went on
    # after it was written, so add an estimate for the rest.
    unrecorded, unpriced = 0.0, False
    if cost:
        seen = defaultdict(Counter)
        for actor in [main] + subs:
            for model, tok in actor["tokens"].items():
                seen[model].update(tok)
        recorded = cost.get("modelUsage") or {}
        for model, tok in seen.items():
            extra = weighted(tok) - weighted(usage_tokens(recorded.get(model) or {}))
            if extra > 0.02 * weighted(tok):
                if model in rates:
                    unrecorded += rates[model]["per_unit"] * extra
                else:
                    unpriced = True
    if cost and (unrecorded or unpriced):
        total = None if unpriced else (cost.get("totalCostUSD") or 0.0) + unrecorded
        source = "n/a" if unpriced else "cost-state+estimate"
    elif cost:
        total, source = cost.get("totalCostUSD") or 0.0, "cost-state"
    elif lead_cost is not None and agents_cost is not None:
        total, source = lead_cost + agents_cost, "estimate"
    else:
        total, source = None, "n/a"

    all_events = main["events"] + [e for a in subs for e in a["events"]]
    kinds = Counter((e["kind"], e["source"]) for e in all_events)
    ask_waits = [e["wait_s"] for e in all_events if e["kind"] == "hook_ask" and e["wait_s"] is not None]
    plugin_used = any(s.startswith(PLUGIN + ":") for s in main["skills"]) or any(
        str(s["type"]).startswith(PLUGIN + ":") for s in main["spawns"]) or kinds[("hook_ask", "plugin-guard")] > 0
    spawn_types = Counter(short_type(s["type"]) for s in main["spawns"])
    first, last = main["first"], main["last"]
    ctx = main["contexts"]
    rw = main["cache_rewrites"]
    rw_cost = rewrite_cost(rw, rates)
    calls = main["call_classes"]
    sess = {
        "project": main["project"], "session": main["session"], "start": first.isoformat() if first else "",
        "end": last.isoformat() if last else "", "uses_plugin": plugin_used,
        "plugin_version": version_at(history, first),
        "plugin_skills": " ".join(sorted({s.split(":", 1)[-1] for s in main["skills"] if s.startswith(PLUGIN)})),
        "wall_h": round((last - first).total_seconds() / 3600, 1) if first and last else 0,
        "active_h_main": round(main["active_s"] / 3600, 2),
        "api_h": round((cost.get("totalAPIDuration") or 0) / 3.6e6, 2),
        "cost_usd": round(total, 2) if total is not None else None, "cost_source": source, "has_cost": bool(cost),
        "lead_cost_usd": round(lead_cost, 2) if lead_cost is not None else None,
        "lead_effort": main_effort(main["efforts"]),
        "cache_rewrites": len(rw), "cache_rewrite_cost_usd": round(rw_cost, 2) if rw_cost is not None else None,
        "rewrites_after_user": sum(1 for r in rw if r["after"] == "user"),
        "rewrites_after_tool_result": sum(1 for r in rw if r["after"] == "tool_result"),
        "rewrites_after_agent": sum(1 for r in rw if r["after"] == "agent_finished"),
        "rewrite_idle_min_median": round(statistics.median(r["idle_s"] for r in rw if r["idle_s"] is not None) / 60)
        if any(r["idle_s"] is not None for r in rw) else None,
        "agents_cost_usd": round(agents_cost, 2) if agents_cost is not None else None,
        "cost_by_model": json.dumps({m: round(v, 2) for m, v in model_cost.items()}),
        "lead_model": max(main["tokens"], key=lambda m: main["tokens"][m]["output"]) if main["tokens"] else "",
        "requests_main": len(ctx), "ctx_first": ctx[0] if ctx else 0,
        "ctx_median": int(statistics.median(ctx)) if ctx else 0, "ctx_max": max(ctx) if ctx else 0,
        "tokens_reread_m": round(sum(ctx) / 1e6, 1), "large_ctx_requests": sum(1 for c in ctx if c > LARGE_CONTEXT),
        "calls_orchestrate": calls["orchestrate"], "calls_investigate": calls["investigate"],
        "calls_hands_on": calls["hands-on"], "calls_read": calls["read"], "calls_other": calls["other"],
        "agent_spawns": sum(spawn_types.values()), "spawns_by_type": json.dumps(dict(spawn_types)),
        "agents_unfinished": sum(1 for a in subs if (a.get("meta") or {}).get("finished") is False),
        "prs_created": len(prs_created), "prs_merged": len(prs_merged),
        "asks_plugin": kinds[("hook_ask", "plugin-guard")], "asks_global_guard": kinds[("hook_ask", "global-destructive-guard")],
        "asks_other_hook": kinds[("hook_ask", "other-hook")],
        "hook_denies": sum(v for (k, _), v in kinds.items() if k == "hook_deny"),
        "ask_wait_min_total": round(sum(ask_waits) / 60, 1),
        "user_rejected": sum(v for (k, _), v in kinds.items() if k == "user_rejected"),
        "builtin_denied": sum(v for (k, _), v in kinds.items() if k == "builtin_denied"),
        "harness_blocked": sum(v for (k, _), v in kinds.items() if k == "harness_blocked"),
        "probable_native_prompts": sum(v for (k, _), v in kinds.items() if k == "probable_native_prompt"),
        "agents_waiting_permission": sum(v for (k, _), v in kinds.items() if k == "agent_waiting_permission"),
        "interrupts": sum(v for (k, _), v in kinds.items() if k == "interrupt"),
        "ask_user_questions": sum(v for (k, _), v in kinds.items() if k == "ask_user"),
        "api_errors": main["api_errors"] + sum(a["api_errors"] for a in subs),
        "compactions": main["compactions"], "permission_modes": " ".join(sorted(main["modes"])),
        "review_spawns": sum(v for t, v in spawn_types.items() if t in REVIEW_TYPES),
        "_usage": main["usage_log"],
        "_spawns": [{**s, "verdict": verdict_by_spawn.get(s["tool_use_id"], ""),
                     "item": canonical_item(s["keys"], prs_created)} for s in main["spawns"]],
        "_prs_merged": {canonical_item([n], prs_created): ts for n, ts in prs_merged.items()},
    }
    return sess, arows


# ---------------------------------------------------------------- report

def table(headers, rows):
    out = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    for r in rows:
        out.append("| " + " | ".join(str(c).replace("|", "\\|") for c in r) + " |")
    return "\n".join(out)


def money(v, source=""):
    if v is None:
        return "n/a"
    return ("~" if source and source != "cost-state" else "") + f"${v:.2f}"


def total_of(values, n_total=None):
    """'$x.xx', '$x.xx (k n/a)' when some are unknown, 'n/a' when all are."""
    known = [v for v in values if v is not None]
    n_total = len(values) if n_total is None else n_total
    if not known:
        return "n/a"
    missing = n_total - len(known)
    return f"${sum(known):.2f}" + (f" ({missing} n/a)" if missing else "")


def share(part, whole):
    return f"{part / whole:.0%}" if whole else "-"


def build_report(sessions, agents, events, missing, rates, projects, since, metrics=None, baseline=None, window=""):
    L = []
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    plugin = [s for s in sessions if s["uses_plugin"]]
    L.append(f"# dev-team-starter insights ({now})\n")
    L.append("Source: Claude Code transcripts (read-only). Commands are truncated and redacted. Session cost is Claude "
             "Code's own `cost-state` figure (API list-price equivalent; on a subscription this is value consumed, not money "
             "billed). Lead and agent costs, and sessions without a `cost-state` record (marked `~`), are **estimates** "
             "from tokens at prices fitted to those records (see the last section).\n")
    if since:
        L.append(f"Sessions active since {since.date()} only.\n")
    if missing:
        L.append("**No transcripts found for:** " + ", ".join(missing) + "\n")

    # 0. summary
    L.append("## 0. Summary (sessions that used the plugin)\n")
    p_cost = [s["cost_usd"] for s in plugin if s["cost_usd"] is not None]
    lead = sum(s["lead_cost_usd"] or 0 for s in plugin if s["agent_spawns"])
    agent_sum = sum(s["agents_cost_usd"] or 0 for s in plugin if s["agent_spawns"])
    asks_p = [e for e in events if e["kind"] == "hook_ask" and e["session"] in {s["session"] for s in plugin}]
    reqs = sum(s["requests_main"] for s in plugin)
    big = sum(s["large_ctx_requests"] for s in plugin)
    items = item_rows(sessions, agents)
    merged = [i for i in items if i["merged"]]
    merged_known = [i["agent_cost"] for i in merged if not i["cost_unknown"]]
    L.append(table(["measure", "value"], [
        ["plugin sessions", len(plugin)],
        ["cost (all plugin sessions)", total_of([s["cost_usd"] for s in plugin])],
        ["lead vs agents, in sessions with agents", f"{share(lead, lead + agent_sum)} lead / {share(agent_sum, lead + agent_sum)} agents"],
        ["lead requests above 250k context", f"{big} of {reqs} ({share(big, reqs)})"],
        ["approval prompts per plugin session", f"{len(asks_p) / len(plugin):.1f}" if plugin else "-"],
        ["approval prompts answered after > 10 min", sum(1 for e in asks_p if (e['wait_s'] or 0) > 600)],
        ["items merged / agent cost per merged item (median of known)",
         f"{len(merged)} / " + (f"${statistics.median(merged_known):.2f}" if merged_known else "n/a")],
    ]))
    L.append("")

    if metrics is not None:
        L.append("## 0b. Checkpoint metrics\n")
        L.append((f"Sessions {window}. " if window else "") + "Definitions: `docs/IMPROVEMENT_PLAN.md` (M1-M11). "
                 + ("Baseline: " + str((baseline or {}).get("label", "given file")) + "." if baseline else "No baseline given.") + "\n")
        L.append(metrics_table(metrics, baseline))
        L.append("")

    # 1. overview per project
    L.append("## 1. Overview per project\n")
    rows = []
    for p in sorted({s["project"] for s in sessions}):
        ss = [s for s in sessions if s["project"] == p]
        asks = sum(s["asks_plugin"] + s["asks_global_guard"] + s["asks_other_hook"] for s in ss)
        known = [s["cost_usd"] for s in ss if s["cost_usd"] is not None]
        est = any(s["cost_source"] not in ("cost-state", "n/a") for s in ss)
        rows.append([p, len(ss), sum(s["uses_plugin"] for s in ss), ("~" if est and known else "") + total_of(known),
                     sum(1 for s in ss if s["cost_usd"] is None), f"{sum(s['active_h_main'] for s in ss):.1f}",
                     sum(s["agent_spawns"] for s in ss), asks, f"{sum(s['ask_wait_min_total'] for s in ss):.0f}",
                     sum(s["user_rejected"] + s["builtin_denied"] + s["harness_blocked"] for s in ss)])
    L.append(table(["project", "sessions", "with plugin", "cost", "sessions without cost", "active h (main)",
                    "agent runs", "hook approval prompts", "minutes until answered", "rejected/blocked"], rows))
    L.append("\n*active h* = time between transcript records with gaps over 5 min counted as idle. "
             "*minutes until answered* = time from tool call to result for prompted calls (includes run time; an upper bound on waiting).\n")

    # 2. approvals
    asks = [e for e in events if e["kind"] in ("hook_ask", "hook_deny")]
    L.append(f"## 2. Approval prompts from hooks ({len(asks)})\n")
    by_src = defaultdict(list)
    for e in asks:
        by_src[(e["source"], e["kind"], e["reason_code"])].append(e)
    rows = []
    for (src, kind, rc), es in sorted(by_src.items(), key=lambda kv: -len(kv[1])):
        waits = [e["wait_s"] for e in es if e["wait_s"] is not None]
        oc = Counter(e["outcome"] for e in es)
        rows.append([src, kind.replace("hook_", ""), rc, len(es), oc.get("ran", 0) + oc.get("ran-with-error", 0),
                     oc.get("rejected", 0), f"{statistics.median(waits):.0f}s" if waits else "-"])
    L.append(table(["source", "decision", "reason", "count", "then ran", "rejected", "median wait"], rows))
    L.append("\n### By command category (what was being approved)\n")
    by_cat = defaultdict(list)
    for e in asks:
        by_cat[(e["source"], e["category"])].append(e)
    rows = []
    for (src, cat), es in sorted(by_cat.items(), key=lambda kv: -len(kv[1])):
        ex = "; ".join(f"`{e['command'][:90]}`" for e in es[:2])
        rows.append([src, cat, len(es), sum(1 for e in es if e["outcome"].startswith("ran")), ex])
    L.append(table(["source", "category", "count", "approved", "examples (redacted)"], rows))
    L.append("\n*then ran / approved* = the call executed after the prompt, i.e. the user said yes. "
             "A category that is almost always approved is a candidate for a narrower rule.\n")

    # 3. other friction
    L.append("## 3. Other friction and blockers\n")
    kinds = Counter(e["kind"] for e in events if e["kind"] not in ("hook_ask", "hook_deny"))
    labels = {
        "ask_user": "questions the agent asked you (AskUserQuestion)",
        "user_rejected": "tool calls you rejected at a native prompt",
        "builtin_denied": "Claude Code built-in safety denials",
        "harness_blocked": "harness blocks (e.g. sleep-polling)",
        "agent_waiting_permission": "agents that stopped to wait for a permission answer",
        "probable_native_prompt": "Edit/Write calls that took >20s with no hook (probable native prompt, estimate)",
        "interrupt": "times you interrupted the agent",
    }
    L.append(table(["event", "count"], [[labels.get(k, k), v] for k, v in kinds.most_common()]))
    L.append("")
    other = [e for e in events if e["kind"] in ("builtin_denied", "harness_blocked", "user_rejected")]
    if other:
        L.append("### Rejected or blocked calls\n")
        L.append(table(["project", "actor", "kind", "category", "command (redacted)"],
                       [[e["project"], e["actor"], e["kind"], e["category"], f"`{e['command'][:100]}`"] for e in other[:30]]))
        L.append("")
    L.append(table(["signal", "count"], [
        ["API errors", sum(s["api_errors"] for s in sessions)],
        ["context compactions (main)", sum(s["compactions"] for s in sessions)],
        ["agent runs not finished", sum(s["agents_unfinished"] for s in sessions)],
    ]))
    L.append("")

    # 4. lead efficiency
    L.append("## 4. Lead (main session) efficiency, plugin sessions\n")
    rows = []
    for s in sorted(plugin, key=lambda s: s["start"]):
        calls = s["calls_orchestrate"] + s["calls_investigate"] + s["calls_hands_on"] + s["calls_read"] + s["calls_other"]
        rows.append([s["project"], s["session"][:8], s["plugin_version"], s["lead_model"].replace("claude-", ""),
                     money(s["cost_usd"], s["cost_source"]), money(s["lead_cost_usd"], "estimate"), s["requests_main"], f"{s['ctx_first'] // 1000}k",
                     f"{s['ctx_median'] // 1000}k", f"{s['ctx_max'] // 1000}k", s["tokens_reread_m"], s["large_ctx_requests"],
                     share(s["calls_orchestrate"], calls), share(s["calls_investigate"] + s["calls_read"], calls),
                     share(s["calls_hands_on"], calls)])
    L.append(table(["project", "session", "plugin", "lead model", "session cost", "lead cost", "requests", "context first",
                    "context median", "context max", "M tokens re-read", "requests >250k", "orchestrate",
                    "investigate/read", "hands-on"], rows))
    L.append("\nEvery lead request re-reads its whole context, so lead cost grows with *requests × context*. "
             "Investigation and hands-on calls are heuristic classes (Bash that edits files counts as hands-on); "
             "they are work an agent with a ~30k starting context could do.\n")

    L.append("## 4b. Lead cache rewrites (idle over the cache lifetime)\n")
    rows = [[s["project"], s["session"][:8], s["cache_rewrites"], money(s["cache_rewrite_cost_usd"], "estimate"),
             share(s["cache_rewrite_cost_usd"] or 0, s["lead_cost_usd"] or 0), s["rewrites_after_user"],
             s["rewrites_after_tool_result"], s["rewrites_after_agent"], s["rewrite_idle_min_median"] or "-"]
            for s in sorted(plugin, key=lambda s: s["start"]) if s["cache_rewrites"]]
    L.append(table(["project", "session", "rewrites", "rewrite cost", "of lead cost", "after user returned",
                    "after a long tool call or prompt", "after an agent finished", "median idle min"], rows)
             if rows else "No cache rewrites.\n")
    L.append("\nThe prompt cache lives at most an hour from its last use. The first lead request after a longer pause "
             "re-writes the whole context at the cache-write price (40x a cache read). A fresh session writes only its "
             "start context; a keep-alive within the hour costs one cache read.\n")

    # 5. agents
    L.append("## 5. Agents: runs, time and cost (estimated from their tokens)\n")
    by_type = defaultdict(list)
    for a in agents:
        by_type[a["type"]].append(a)

    def known(rs):
        return [a["est_cost_usd"] for a in rs if a["est_cost_usd"] is not None]

    rows = []
    for t, rs in sorted(by_type.items(), key=lambda kv: -sum(known(kv[1]))):
        mins, costs = [a["active_min"] for a in rs], known(rs)
        verdicts = Counter(v for a in rs for v in a["verdicts"])
        models = Counter(a["model"] for a in rs)
        efforts = Counter(a["effort"] or "?" for a in rs)
        rows.append([t, len(rs), sum(a["rounds"] for a in rs), total_of([a["est_cost_usd"] for a in rs]),
                     f"${statistics.median(costs):.2f}" if costs else "n/a", ", ".join(f"{m} {n}" for m, n in models.most_common()),
                     ", ".join(f"{e} {n}" for e, n in efforts.most_common()),
                     f"{statistics.median([a['first_context'] for a in rs]) // 1000:.0f}k",
                     f"{statistics.median(mins):.0f}", f"{pct(mins, 0.9):.0f}", sum(a["tool_errors"] for a in rs),
                     sum(a["hook_asks"] for a in rs), ", ".join(f"{k} {v}" for k, v in verdicts.most_common()) or "-"])
    L.append(table(["agent type", "runs", "rounds", "cost", "median cost/run", "models", "effort", "starting context", "median active min",
                    "p90 active min", "failed tool calls", "approval prompts", "verdicts"], rows))
    L.append("\n*failed tool calls* include ordinary non-zero exits (a failing test, `grep` with no match).\n")

    # 6. security routing
    sec = [a for a in agents if a["type"] == "security-reviewer"]
    L.append(f"## 6. Security review routing ({len(sec)} runs)\n")
    if sec:
        L.append(table(["measure", "value"], [
            ["runs with a named trigger (`trigger:` in the description)", f"{sum(a['trigger_named'] for a in sec)} of {len(sec)}"],
            ["models used", ", ".join(f"{m} {n}" for m, n in Counter(a["model"] for a in sec).most_common())],
            ["runs the lead asked to run on opus", sum(1 for a in sec if a["model_requested"] == "opus")],
            ["cost", total_of([a["est_cost_usd"] for a in sec])],
        ]))
        L.append("")
        L.append(table(["project", "description", "item", "model", "trigger named", "verdicts", "cost"],
                       [[a["project"], a["description"][:60], a["item"] or "-", a["model"], "yes" if a["trigger_named"] else "no",
                         ", ".join(a["verdicts"]) or "-", money(a["est_cost_usd"])] for a in sorted(sec, key=lambda a: a["start"])]))
        L.append("\nSince plugin 1.2.0 every security review should name its trigger, and only auth, access-rule, crypto, "
                 "payment and baseline reviews should run on opus.\n")

    # 7. work items
    L.append("## 7. Work items (agent runs grouped by issue key or PR)\n")
    rows = [[i["project"], i["item"], "yes" if i["merged"] else "no", i["runs"], i["review_runs"],
             ", ".join(i["verdicts"]) or "-", ("n/a" if i["cost_unknown"] and not i["agent_cost"] else f"${i['agent_cost']:.2f}" + (" +n/a" if i["cost_unknown"] else "")),
             f"{i['hours_to_merge']:.1f}" if i["hours_to_merge"] is not None else "-", i["by_type"]]
            for i in sorted(items, key=lambda i: -i["agent_cost"])]
    L.append(table(["project", "item", "merged", "agent runs", "review rounds", "review verdicts in order", "agent cost",
                    "hours first run → merge", "runs by type"], rows[:40]))
    L.append("\nAn item is the tracker key (GH-n, T-n) or a PR number; a PR is mapped to the key in its title when the "
             "transcript shows it being created. *merged* = a successful `gh pr merge` in the transcripts, or a commit on the integration branch that names the item.\n")

    # 8. sessions
    L.append("## 8. Sessions\n")
    rows = [[s["project"], s["session"][:8], s["start"][:10], s["plugin_version"], "yes" if s["uses_plugin"] else "no",
             s["plugin_skills"] or "-", money(s["cost_usd"], s["cost_source"]), s["active_h_main"], s["agent_spawns"],
             s["prs_merged"], s["asks_plugin"], s["asks_global_guard"], s["permission_modes"]]
            for s in sorted(sessions, key=lambda s: s["start"])]
    L.append(table(["project", "session", "start", "plugin version", "plugin", "skills", "cost", "active h", "agents",
                    "PRs merged", "plugin asks", "global-guard asks", "permission modes"], rows))

    # 9. cost model
    L.append("\n## 9. Cost model\n")
    L.append(f"Price structure relative to uncached input: {RATIOS}. One scale per model is fitted to this run's "
             "`cost-state` records; the error shows how well the structure fits that model.\n")
    L.append(table(["model", "sessions", "USD per 1M input-equivalent tokens", "median error", "max error"],
                   [[m, r["n"], f"{r['per_unit'] * 1e6:.2f}", f"{r['median_err']:.1%}", f"{r['max_err']:.1%}"]
                    for m, r in sorted(rates.items())]))

    # 10. gaps
    L.append("\n## 10. What this data cannot tell you\n")
    L.append("- Native Claude Code permission prompts that you **approved** leave no record; only hook prompts, rejections "
             "and slow Edit/Write calls are visible.\n"
             "- Whether the result was good: defects found later, reverted PRs and your satisfaction are not in the transcripts.\n"
             "- PRs created or merged outside these sessions (GitHub UI, other tools) are not counted.\n"
             "- The plugin version is the plugin commit at the session start; uncommitted plugin edits are not visible.\n"
             "- Work done in other tools (Codex, Cursor, Paseo agents on other providers) is not included.\n")
    return "\n".join(L) + "\n"


# Preferred direction per checkpoint metric ("down" = lower is better). Context-only metrics have none.
METRIC_DIRECTION = {
    "M1_prompts_per_session": "down", "M1_plugin_guard_prompts_per_session": "down",
    "M1_global_guard_prompts_per_session": "down", "M3_prompts_over_10min_per_session": "down",
    "M5_harness_blocks_per_session": "down", "agents_waiting_permission_per_session": "down",
    "interrupts_per_session": "down", "M6_cost_per_session": "down", "M6_lead_share": "down",
    "M7_review_runs_per_merged_item": "down", "M8_lead_requests_over_250k_share": "down",
    "M8_lead_context_median": "down", "M8_lead_requests_per_session": "down", "M9_lead_orchestrate_share": "up", "M14_agent_time_in_parallel_share": "up", "Q1_first_pass_approval_share": "up", "Q2_revert_share": "down", "Q3_rework_share": "down", "Q4_main_ci_failure_share": "down", "M12_lead_cache_rewrite_share": "down", "M12_lead_cache_rewrites_per_session": "down",
    "M10_agent_cost_per_merged_item_median": "down", "M10_all_in_cost_per_merged_item": "down",
    "M11_security_trigger_named_share": "up", "M11_security_opus_share": "down",
    "M11_security_runs_per_merged_item": "down",
}


def checkpoint_metrics(sessions, agents, events):
    """The improvement plan's metrics (M1-M11) over the sessions that used the plugin."""
    ps = [s for s in sessions if s["uses_plugin"]]
    ids = {s["session"] for s in ps}
    ids8 = {i[:8] for i in ids}
    n = len(ps)
    asks = [e for e in events if e["kind"] == "hook_ask" and e["session"] in ids]
    ags = [a for a in agents if a["session"] in ids8]
    items = item_rows(ps, ags)
    merged = [i for i in items if i["merged"]]
    par = parallelism(ags)
    team = [s for s in ps if s["agent_spawns"] and s["lead_cost_usd"] is not None and s["agents_cost_usd"] is not None]
    lead, agc = sum(s["lead_cost_usd"] for s in team), sum(s["agents_cost_usd"] for s in team)
    reqs, big = sum(s["requests_main"] for s in ps), sum(s["large_ctx_requests"] for s in ps)
    calls = sum(s["calls_orchestrate"] + s["calls_investigate"] + s["calls_hands_on"] + s["calls_read"] + s["calls_other"] for s in ps)
    costs = [s["cost_usd"] for s in ps if s["cost_usd"] is not None]
    verdicts = [v for a in ags if a["type"] in REVIEW_TYPES for v in a["verdicts"]]
    sec = [a for a in ags if a["type"] == "security-reviewer"]
    known_item_costs = [i["agent_cost"] for i in merged if not i["cost_unknown"]]

    def per(x):
        return round(x / n, 2) if n else None

    def ratio(a, b):
        return round(a / b, 3) if b else None

    return {
        "plugin_sessions": n,
        "sessions_with_agents": sum(1 for s in ps if s["agent_spawns"]),
        "merged_items": len(merged),
        "M1_prompts_per_session": per(len(asks)),
        "M1_plugin_guard_prompts_per_session": per(sum(1 for e in asks if e["source"] == "plugin-guard")),
        "M1_global_guard_prompts_per_session": per(sum(1 for e in asks if e["source"] == "global-destructive-guard")),
        "M2_prompts_approved_share": ratio(sum(1 for e in asks if e["outcome"].startswith("ran")), len(asks)),
        "M3_prompts_over_10min_per_session": per(sum(1 for e in asks if (e["wait_s"] or 0) > 600)),
        "M5_harness_blocks_per_session": per(sum(s["harness_blocked"] for s in ps)),
        "agents_waiting_permission_per_session": per(sum(s["agents_waiting_permission"] for s in ps)),
        "interrupts_per_session": per(sum(s["interrupts"] for s in ps)),
        "M6_cost_per_session": round(sum(costs) / len(costs), 2) if costs else None,
        "M6_lead_share": ratio(lead, lead + agc),
        "M7_review_runs_per_merged_item": round(sum(i["review_runs"] for i in merged) / len(merged), 2) if merged else None,
        "M7_changes_requested_share": ratio(verdicts.count("CHANGES REQUESTED"), len(verdicts)),
        "M8_lead_requests_over_250k_share": ratio(big, reqs),
        "M8_lead_context_median": int(statistics.median([s["ctx_median"] for s in ps])) if ps else None,
        "M8_lead_requests_per_session": per(reqs),
        "M9_lead_orchestrate_share": ratio(sum(s["calls_orchestrate"] for s in ps), calls),
        "M12_lead_cache_rewrite_share": ratio(sum(s["cache_rewrite_cost_usd"] or 0 for s in ps),
                                              sum(s["lead_cost_usd"] or 0 for s in ps)),
        "M12_lead_cache_rewrites_per_session": per(sum(s["cache_rewrites"] for s in ps)),
        "M13_planning_cost_share": ratio(sum(a["est_cost_usd"] or 0 for a in ags if a["type"] in PLANNING_TYPES), sum(costs)),
        "M13_planning_runs": sum(1 for a in ags if a["type"] in PLANNING_TYPES),
        "M14_max_parallel_agents_median": statistics.median(v["max_parallel"] for v in par.values()) if par else None,
        "M14_agent_time_in_parallel_share": ratio(sum(v["parallel_share"] for v in par.values()), len(par)),
        "Q1_first_pass_approval_share": first_pass_share(items),
        "M10_agent_cost_per_merged_item_median": round(statistics.median(known_item_costs), 2) if known_item_costs else None,
        "M10_all_in_cost_per_merged_item": round(sum(costs) / len(merged), 2) if merged and costs else None,
        "M11_security_runs": len(sec),
        "M11_security_trigger_named_share": ratio(sum(a["trigger_named"] for a in sec), len(sec)),
        "M11_security_opus_share": ratio(sum(1 for a in sec if "opus" in str(a["model"])), len(sec)),
        "M11_security_runs_per_merged_item": ratio(len(sec), len(merged)),
        "lead_models": dict(Counter(s["lead_model"] for s in ps)),
    }


def metrics_table(metrics, baseline=None):
    base = (baseline or {}).get("metrics", {})
    rows = []
    for k, v in metrics.items():
        b = base.get(k)
        change = "-"
        if isinstance(v, (int, float)) and isinstance(b, (int, float)) and not isinstance(v, bool) and b:
            change = f"{(v - b) / b:+.0%}"
        show = json.dumps(v) if isinstance(v, dict) else ("n/a" if v is None else v)
        shown_b = json.dumps(b) if isinstance(b, dict) else ("n/a" if b is None else b) if baseline else "-"
        rows.append([k, show, shown_b, change, METRIC_DIRECTION.get(k, "")])
    return table(["metric", "now", "baseline", "change", "better if"], rows)


def item_rows(sessions, agents):
    """Agent runs grouped per work item, with merge status and cost."""
    items = {}
    merged_at = {}
    for s in sessions:
        for item, ts in s["_prs_merged"].items():
            merged_at[(s["project"], item)] = ts
    first_run = {}
    for a in sorted(agents, key=lambda a: a["start"]):
        if not a["item"]:
            continue
        key = (a["project"], a["item"])
        it = items.setdefault(key, {"project": a["project"], "item": a["item"], "runs": 0, "review_runs": 0, "verdicts": [], "first_verdicts": {},
                                    "agent_cost": 0.0, "cost_unknown": False, "types": Counter()})
        it["runs"] += 1
        it["types"][a["type"]] += 1
        if a["type"] in REVIEW_TYPES:
            it["review_runs"] += a["rounds"]
            it["verdicts"] += a["verdicts"]
            if a["verdicts"]:
                it["first_verdicts"].setdefault(a["type"], a["verdicts"][0])
        if a["est_cost_usd"] is None:
            it["cost_unknown"] = True
        else:
            it["agent_cost"] += a["est_cost_usd"]
        start = parse_ts(a["start"])
        if start and (key not in first_run or start < first_run[key]):
            first_run[key] = start
    out = []
    for key, it in items.items():
        m = merged_at.get(key)
        it["merged"] = m is not None
        hours = (m - first_run[key]).total_seconds() / 3600 if m and key in first_run else None
        it["hours_to_merge"] = hours if hours is None or hours >= 0 else None      # merged before the first run in this window
        it["by_type"] = ", ".join(f"{t} {n}" for t, n in it.pop("types").most_common())
        out.append(it)
    return out


# ---------------------------------------------------------------- output

def write_outputs(out_dir, sessions, agents, events, report):
    os.makedirs(out_dir, mode=0o700, exist_ok=True)
    with open(os.path.join(out_dir, "events.jsonl"), "w", encoding="utf-8") as fh:
        for e in events:
            fh.write(json.dumps(e, ensure_ascii=False) + "\n")
    srows = [{k: v for k, v in s.items() if not k.startswith("_")} for s in sessions]
    arows = [{k: v for k, v in a.items() if not k.startswith("_")} for a in agents]
    for name, rows in (("sessions.csv", srows), ("agents.csv", arows)):
        with open(os.path.join(out_dir, name), "w", newline="", encoding="utf-8") as fh:
            if rows:
                w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
                w.writeheader()
                w.writerows({k: ", ".join(v) if isinstance(v, list) else v for k, v in r.items()} for r in rows)
    with open(os.path.join(out_dir, "report.md"), "w", encoding="utf-8") as fh:
        fh.write(report)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--project", action="append", required=True, help="project path (repeatable)")
    ap.add_argument("--projects-root", default=os.path.expanduser("~/.claude/projects"))
    ap.add_argument("--since", help="YYYY-MM-DD: only sessions active on or after this date")
    ap.add_argument("--out", help="output dir (default ~/.dev-team-insights/<timestamp>)")
    ap.add_argument("--started-since", help="YYYY-MM-DD: keep only sessions that started on or after this date")
    ap.add_argument("--started-until", help="YYYY-MM-DD: keep only sessions that started before this date")
    ap.add_argument("--baseline", help="metrics.json of an earlier run, to compare the checkpoint metrics with")
    ap.add_argument("--lead-model", help="keep only sessions whose lead (main) model contains this text, e.g. sonnet or opus")
    ap.add_argument("--plugin-repo", default=os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                    help="plugin git repo, to show the plugin version each session started with (default: this repo)")
    ap.add_argument("--github", action="store_true",
                    help="add quality after merge from GitHub (read-only gh calls: reverts, fix PRs, CI on the default branch)")
    args = ap.parse_args(argv)
    since = datetime.strptime(args.since, "%Y-%m-%d").replace(tzinfo=timezone.utc) if args.since else None
    out = args.out or os.path.expanduser("~/.dev-team-insights/" + datetime.now().strftime("%Y%m%d-%H%M%S"))
    sessions, agents, events, missing, rates = collect(args.project, args.projects_root, since, args.plugin_repo)
    lo = datetime.strptime(args.started_since, "%Y-%m-%d").replace(tzinfo=timezone.utc) if args.started_since else None
    hi = datetime.strptime(args.started_until, "%Y-%m-%d").replace(tzinfo=timezone.utc) if args.started_until else None
    window = " ".join(x for x in (f"started on or after {args.started_since}" if lo else "",
                                  f"started before {args.started_until}" if hi else "",
                                  f"with a {args.lead_model} lead" if args.lead_model else "") if x)
    if lo or hi or args.lead_model:
        keep = {s["session"] for s in sessions
                if (st := parse_ts(s["start"])) and (not lo or st >= lo) and (not hi or st < hi)
                and (not args.lead_model or args.lead_model in s["lead_model"])}
        sessions = [s for s in sessions if s["session"] in keep]
        agents = [a for a in agents if a["session"] in {k[:8] for k in keep}]
        events = [e for e in events if e["session"] in keep]
    starts = [parse_ts(s["start"]) for s in sessions if s["start"]]
    if starts:
        add_git_merges(sessions, args.project, lo or since or min(starts))
    baseline = None
    if args.baseline:
        with open(args.baseline, encoding="utf-8") as fh:
            baseline = json.load(fh)
    metrics = checkpoint_metrics(sessions, agents, events)
    if args.github:
        metrics.update(github_quality(args.project, lo or since))
    report = build_report(sessions, agents, events, missing, rates, args.project, since, metrics, baseline, window)
    write_outputs(out, sessions, agents, events, report)
    with open(os.path.join(out, "metrics.json"), "w", encoding="utf-8") as fh:
        json.dump({"generated": datetime.now(timezone.utc).isoformat(timespec="seconds"), "window": window or "all sessions",
                   "projects": [os.path.basename(os.path.abspath(os.path.expanduser(p))) for p in args.project],
                   "metrics": metrics}, fh, indent=2)
    print(f"{len(sessions)} sessions, {len(agents)} agent runs, {len(events)} events -> {out}")
    if missing:
        print("no transcripts for: " + ", ".join(missing), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
