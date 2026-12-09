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
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone

PLUGIN = "dev-team-starter"
IDLE_CAP_S = 300          # a gap longer than this counts as idle, not work
SLOW_RESULT_S = 20        # Edit/Write slower than this, with no hook ask: probable native prompt
FAST_TOOLS = {"Edit", "Write", "NotebookEdit"}
REVIEW_TYPES = {"qa-engineer", "security-reviewer"}
# Relative token weights used only to split a model's session cost across the
# main session and its agents. The absolute cost comes from Claude Code's own
# cost-state record; these weights affect only the per-agent split (an estimate).
WEIGHTS = {"input": 1.0, "cache_create": 1.25, "cache_read": 0.1, "output": 5.0}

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
VERDICT = re.compile(r"VERDICT:\s*\**\s*(APPROVED|CHANGES REQUESTED|BLOCKED|GO|NO-GO|NO GO)", re.I)


# ---------------------------------------------------------------- helpers

def redact(text, limit=140):
    s = re.sub(r"\s*\n\s*", " ⏎ ", str(text or "")).strip()
    s = re.sub(r"[ \t]+", " ", s)
    for pat, rep in SECRET_PATTERNS:
        s = pat.sub(rep, s)
    return s[:limit]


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
    words = [w for w in re.split(r"\s+", rest) if w and "=" not in w and w not in ("rtk", "proxy", "&&", "sudo")]
    return f"other:{words[0] if words else '?'}"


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
    last_text = ""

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

        if rtype == "assistant":
            mid = msg.get("id")
            usage = msg.get("usage")
            if usage and mid not in seen_msg:
                seen_msg.add(mid)
                c = tokens[msg.get("model") or "?"]
                c["input"] += usage.get("input_tokens") or 0
                c["output"] += usage.get("output_tokens") or 0
                c["cache_read"] += usage.get("cache_read_input_tokens") or 0
                c["cache_create"] += usage.get("cache_creation_input_tokens") or 0
            for item in msg.get("content") or []:
                if not isinstance(item, dict):
                    continue
                if item.get("type") == "text" and item.get("text"):
                    last_text = item["text"]
                if item.get("type") != "tool_use":
                    continue
                name, inp = item.get("name"), item.get("input") or {}
                uses[item.get("id")] = (name, inp, ts)
                if name in ("Agent", "Task"):
                    spawns.append({"tool_use_id": item.get("id"), "type": inp.get("subagent_type") or "general-purpose",
                                   "description": inp.get("description") or "", "ts": ts,
                                   "keys": issue_keys(inp.get("description"), str(inp.get("prompt") or "")[:600])})
                elif name == "Skill":
                    skills.append(str(inp.get("skill") or ""))
                elif name == "AskUserQuestion":
                    questions.append((item.get("id"), [q.get("header", "") for q in inp.get("questions") or [] if isinstance(q, dict)]))

        elif rtype == "user":
            content = msg.get("content")
            if isinstance(content, str) and "[Request interrupted by user" in content:
                interrupts.append(ts)
            for item in content if isinstance(content, list) else []:
                if not isinstance(item, dict):
                    continue
                if item.get("type") == "text" and "[Request interrupted by user" in (item.get("text") or ""):
                    interrupts.append(ts)
                if item.get("type") == "tool_result":
                    cls = classify_result(content_text(item.get("content")), bool(item.get("is_error")))
                    results[item.get("tool_use_id")] = (ts, cls)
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

    return {
        "path": path, "project": project, "session": session_id, "actor": actor, "agent_id": agent_id,
        "first": first, "last": last, "active_s": active, "tokens": tokens, "events": events,
        "spawns": spawns, "skills": skills, "tool_calls": len(uses), "tool_errors": tool_errors,
        "api_errors": api_errors, "compactions": compactions, "modes": modes, "cost": cost,
        "verdict": (VERDICT.search(last_text).group(1).upper() if VERDICT.search(last_text or "") else ""),
    }


def units(counter):
    return sum(counter[k] * w for k, w in WEIGHTS.items())


# ---------------------------------------------------------------- collection

def collect(projects, root, since=None):
    sessions, agents, events, missing = [], [], [], []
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
                sess, arows = summarize_session(main, subs)
                sessions.append(sess)
                agents += arows
                events += main["events"]
                for a in subs:
                    events += a["events"]
    return sessions, agents, events, missing


def summarize_session(main, subs):
    cost = main["cost"] or {}
    model_cost = {m: (u or {}).get("costUSD") or 0.0 for m, u in (cost.get("modelUsage") or {}).items()}
    model_units = Counter()
    for actor in [main] + subs:
        for model, c in actor["tokens"].items():
            model_units[model] += units(c)

    verdict_by_spawn = {a["meta"].get("toolUseId"): a["verdict"] for a in subs if a.get("meta")}
    arows = []
    for a in subs:
        meta = a.get("meta") or {}
        est = 0.0 if cost else None  # no cost-state in the session: unknown, not zero
        tok = Counter()
        for model, c in a["tokens"].items():
            tok.update(c)
            if est is not None and model_units[model]:
                est += model_cost.get(model, 0.0) * units(c) / model_units[model]
        spawn = next((s for s in main["spawns"] if s["tool_use_id"] == meta.get("toolUseId")), None)
        arows.append({
            "project": a["project"], "session": a["session"][:8], "agent_id": a["agent_id"], "type": a["actor"],
            "description": redact(meta.get("description") or (spawn or {}).get("description"), 80),
            "model": meta.get("model") or ",".join(a["tokens"].keys()), "background": meta.get("requestShape") == "background",
            "worktree": bool(meta.get("worktreePath")), "start": a["first"].isoformat() if a["first"] else "",
            "active_min": round(a["active_s"] / 60, 1), "input": tok["input"], "output": tok["output"],
            "cache_read": tok["cache_read"], "cache_create": tok["cache_create"],
            "est_cost_usd": round(est, 3) if est is not None else None,
            "tool_calls": a["tool_calls"], "tool_errors": a["tool_errors"],
            "hook_asks": sum(1 for e in a["events"] if e["kind"] == "hook_ask"), "verdict": a["verdict"],
            "finished": meta.get("finished"), "issue_keys": " ".join((spawn or {}).get("keys") or []),
        })

    all_events = main["events"] + [e for a in subs for e in a["events"]]
    kinds = Counter((e["kind"], e["source"]) for e in all_events)
    ask_waits = [e["wait_s"] for e in all_events if e["kind"] == "hook_ask" and e["wait_s"] is not None]
    plugin_used = any(s.startswith(PLUGIN + ":") for s in main["skills"]) or any(
        str(s["type"]).startswith(PLUGIN + ":") for s in main["spawns"]) or kinds[("hook_ask", "plugin-guard")] > 0
    spawn_types = Counter(short_type(s["type"]) for s in main["spawns"])
    first, last = main["first"], main["last"]
    sess = {
        "project": main["project"], "session": main["session"], "start": first.isoformat() if first else "",
        "end": last.isoformat() if last else "", "uses_plugin": plugin_used,
        "plugin_skills": " ".join(sorted({s.split(":", 1)[-1] for s in main["skills"] if s.startswith(PLUGIN)})),
        "wall_h": round((last - first).total_seconds() / 3600, 1) if first and last else 0,
        "active_h_main": round(main["active_s"] / 3600, 2),
        "api_h": round((cost.get("totalAPIDuration") or 0) / 3.6e6, 2),
        "cost_usd": round(cost.get("totalCostUSD") or 0.0, 2), "has_cost": bool(cost),
        "cost_by_model": json.dumps({m: round(v, 2) for m, v in model_cost.items()}),
        "agent_spawns": sum(spawn_types.values()), "spawns_by_type": json.dumps(dict(spawn_types)),
        "agents_unfinished": sum(1 for a in subs if (a.get("meta") or {}).get("finished") is False),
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
        "_spawns": [{**s, "verdict": verdict_by_spawn.get(s["tool_use_id"], "")} for s in main["spawns"]],
    }
    return sess, arows


# ---------------------------------------------------------------- report

def table(headers, rows):
    out = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    for r in rows:
        out.append("| " + " | ".join(str(c).replace("|", "\\|") for c in r) + " |")
    return "\n".join(out)


def build_report(sessions, agents, events, missing, projects, since):
    L = []
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    L.append(f"# dev-team-starter insights ({now})\n")
    L.append("Source: Claude Code transcripts (read-only). Commands are truncated and redacted. "
             "Costs are Claude Code's own `cost-state` figures (API list-price equivalent; on a subscription this is "
             "value consumed, not money billed). Per-agent cost is an **estimate** that splits each model's session "
             f"cost by token weights {WEIGHTS}.\n")
    if since:
        L.append(f"Sessions active since {since.date()} only.\n")
    if missing:
        L.append("**No transcripts found for:** " + ", ".join(missing) + "\n")

    # 1. overview per project
    L.append("## 1. Overview per project\n")
    rows = []
    for p in sorted({s["project"] for s in sessions}):
        ss = [s for s in sessions if s["project"] == p]
        asks = sum(s["asks_plugin"] + s["asks_global_guard"] + s["asks_other_hook"] for s in ss)
        rows.append([p, len(ss), sum(s["uses_plugin"] for s in ss), f"${sum(s['cost_usd'] for s in ss):.2f}",
                     sum(1 for s in ss if not s["has_cost"]), f"{sum(s['active_h_main'] for s in ss):.1f}",
                     f"{sum(s['api_h'] for s in ss):.1f}", sum(s["agent_spawns"] for s in ss), asks,
                     f"{sum(s['ask_wait_min_total'] for s in ss):.0f}",
                     sum(s["user_rejected"] + s["builtin_denied"] + s["harness_blocked"] for s in ss)])
    L.append(table(["project", "sessions", "with plugin", "cost", "sessions w/o cost data", "active h (main)", "API h",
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
    qs = [e for e in events if e["kind"] == "ask_user"]
    if qs:
        L.append("### Questions asked (headers only)\n")
        L.append(table(["project", "actor", "headers", "answered after"],
                       [[e["project"], e["actor"], e["reason_code"], f"{(e['wait_s'] or 0) / 60:.1f} min"] for e in qs[:30]]))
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

    # 4. agents: cost & time
    L.append("## 4. Agents: runs, time and estimated cost\n")
    by_type = defaultdict(list)
    for a in agents:
        by_type[a["type"]].append(a)
    rows = []

    def known(rs):
        return [a["est_cost_usd"] for a in rs if a["est_cost_usd"] is not None]

    for t, rs in sorted(by_type.items(), key=lambda kv: -sum(known(kv[1]))):
        mins = [a["active_min"] for a in rs]
        costs = known(rs)
        verdicts = Counter(a["verdict"] for a in rs if a["verdict"])
        rows.append([t, len(rs), f"${sum(costs):.2f}" + (f" ({len(rs) - len(costs)} n/a)" if len(costs) < len(rs) else ""),
                     f"${statistics.median(costs):.2f}" if costs else "n/a",
                     f"{statistics.median(mins):.0f}", f"{pct(mins, 0.9):.0f}", sum(a["tool_errors"] for a in rs),
                     sum(a["hook_asks"] for a in rs), ", ".join(f"{k} {v}" for k, v in verdicts.most_common()) or "-"])
    L.append(table(["agent type", "runs", "est. cost", "median cost/run", "median active min", "p90 active min",
                    "failed tool calls", "approval prompts", "verdicts"], rows))
    L.append("\n*failed tool calls* include ordinary non-zero exits (a failing test, `grep` with no match); "
             "they are not all problems. *n/a* = the session has no cost record.\n")
    team = [s for s in sessions if s["has_cost"] and s["agent_spawns"] and s["uses_plugin"]]
    team_ids = {s["session"][:8] for s in team}
    team_cost = sum(s["cost_usd"] for s in team)
    agent_cost = sum(a["est_cost_usd"] or 0.0 for a in agents if a["session"] in team_ids)
    if team_cost:
        L.append(f"In the {len(team)} plugin sessions that ran agents and have cost data, agents account for about "
                 f"**{agent_cost / team_cost:.0%}** (${agent_cost:.2f} of ${team_cost:.2f}); the rest is the main (lead) session.\n")

    # 5. review loops
    L.append("## 5. Work items and review rounds\n")
    per_key = defaultdict(Counter)
    verdicts = defaultdict(list)
    for s in sessions:
        for sp in s["_spawns"]:
            for k in sp["keys"][:1]:
                per_key[(s["project"], k)][short_type(sp["type"])] += 1
                if sp["verdict"]:
                    verdicts[(s["project"], k)].append(sp["verdict"])
    rows = []
    for (p, k), c in sorted(per_key.items(), key=lambda kv: -sum(kv[1].values())):
        rows.append([p, k, sum(c.values()), sum(v for t, v in c.items() if t in REVIEW_TYPES),
                     ", ".join(f"{t} {v}" for t, v in c.most_common()), ", ".join(verdicts[(p, k)]) or "-"])
    L.append(table(["project", "item", "agent runs", "review runs", "by type", "review verdicts in order"], rows[:25]))
    L.append("\nItem keys are taken from each Agent call's description (GH-n, T-n, #n). Runs without a key are not listed.\n")

    # 6. sessions
    L.append("## 6. Sessions\n")
    rows = [[s["project"], s["session"][:8], s["start"][:10], "yes" if s["uses_plugin"] else "no", s["plugin_skills"] or "-",
             f"${s['cost_usd']:.2f}" if s["has_cost"] else "n/a", s["active_h_main"], s["agent_spawns"],
             s["asks_plugin"], s["asks_global_guard"], s["permission_modes"]]
            for s in sorted(sessions, key=lambda s: s["start"])]
    L.append(table(["project", "session", "start", "plugin", "skills", "cost", "active h", "agents", "plugin asks",
                    "global-guard asks", "permission modes"], rows))

    # 7. gaps
    L.append("\n## 7. What this data cannot tell you\n")
    L.append("- Native Claude Code permission prompts that you **approved** leave no record; only hook prompts, rejections "
             "and slow Edit/Write calls are visible.\n"
             "- Whether the result was good: defects found later, reverted PRs and your satisfaction are not in the transcripts.\n"
             "- Cost for sessions without a `cost-state` record (older sessions) is missing, not zero.\n"
             "- Work done in other tools (Codex, Cursor, Paseo agents on other providers) is not included.\n")
    return "\n".join(L) + "\n"


# ---------------------------------------------------------------- output

def write_outputs(out_dir, sessions, agents, events, report):
    os.makedirs(out_dir, mode=0o700, exist_ok=True)
    with open(os.path.join(out_dir, "events.jsonl"), "w", encoding="utf-8") as fh:
        for e in events:
            fh.write(json.dumps(e, ensure_ascii=False) + "\n")
    srows = [{k: v for k, v in s.items() if not k.startswith("_")} for s in sessions]
    for name, rows in (("sessions.csv", srows), ("agents.csv", agents)):
        with open(os.path.join(out_dir, name), "w", newline="", encoding="utf-8") as fh:
            if rows:
                w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
                w.writeheader()
                w.writerows(rows)
    with open(os.path.join(out_dir, "report.md"), "w", encoding="utf-8") as fh:
        fh.write(report)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--project", action="append", required=True, help="project path (repeatable)")
    ap.add_argument("--projects-root", default=os.path.expanduser("~/.claude/projects"))
    ap.add_argument("--since", help="YYYY-MM-DD: only sessions active on or after this date")
    ap.add_argument("--out", help="output dir (default ~/.dev-team-insights/<timestamp>)")
    args = ap.parse_args(argv)
    since = datetime.strptime(args.since, "%Y-%m-%d").replace(tzinfo=timezone.utc) if args.since else None
    out = args.out or os.path.expanduser("~/.dev-team-insights/" + datetime.now().strftime("%Y%m%d-%H%M%S"))
    sessions, agents, events, missing = collect(args.project, args.projects_root, since)
    report = build_report(sessions, agents, events, missing, args.project, since)
    write_outputs(out, sessions, agents, events, report)
    print(f"{len(sessions)} sessions, {len(agents)} agent runs, {len(events)} events -> {out}")
    if missing:
        print("no transcripts for: " + ", ".join(missing), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
