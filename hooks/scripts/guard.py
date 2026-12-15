#!/usr/bin/env python3
"""PreToolUse guard for dev-team-starter.

Reads the hook event JSON on stdin and prints a PreToolUse decision:
- "ask"  for production, destructive or costly actions (the user confirms),
- "deny" for a git commit or push whose changes contain likely secrets, and for
  changing the branch of the main checkout when the project protects it,
- nothing (normal permission flow) otherwise.

Project settings come from <project>/.claude/dev-team.json when present.
Fails open on internal errors (prints the error to stderr) so a bug here
never blocks all tool use.
"""
from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import sys

SECRET_PATTERNS = [
    ("private key", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA |PGP )?PRIVATE KEY-----")),
    ("AWS access key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("GitHub token", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{36,}\b|\bgithub_pat_[A-Za-z0-9_]{60,}\b")),
    ("Slack token", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b")),
    ("Stripe live key", re.compile(r"\b(?:sk|rk)_live_[A-Za-z0-9]{16,}\b")),
    ("Anthropic/OpenAI key", re.compile(r"\bsk-(?:ant-)?[A-Za-z0-9_-]{32,}\b")),
    ("Google API key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("JWT", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}")),
    (
        "secret assignment",
        re.compile(
            r"""(?i)\b[A-Z0-9_]*(?:SECRET|PASSWORD|PASSWD|PRIVATE_KEY|SERVICE_ROLE_KEY|API_KEY|ACCESS_TOKEN)\b\s*[:=]\s*["']?(?!\$\{|<|your|changeme|placeholder|example|xxx|\*\*\*|os\.environ/|env:)[A-Za-z0-9/+_.=-]{16,}"""
        ),
    ),
]

# The hook has 30 seconds in total (hooks.json); a commit and a push in one command run two scans.
GITLEAKS_TIMEOUT = 12

ENV_FILE = re.compile(r"(^|/)\.env(\.[^/]*)?$")
ENV_TEMPLATE = re.compile(r"\.(example|sample|template|dist)$")


def emit(decision: str, reason: str) -> None:
    print(
        json.dumps(
            {
                "hookSpecificOutput": {
                    "hookEventName": "PreToolUse",
                    "permissionDecision": decision,
                    "permissionDecisionReason": f"[dev-team-starter] {reason}",
                }
            }
        )
    )


def load_config(project_dir: str) -> dict:
    path = os.path.join(project_dir, ".claude", "dev-team.json")
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def get(cfg: dict, *keys, default=None):
    cur = cfg
    for key in keys:
        if not isinstance(cur, dict) or key not in cur:
            return default
        cur = cur[key]
    return cur


def protected_branches(cfg: dict) -> list[str]:
    names = {get(cfg, "branches", "integration"), get(cfg, "branches", "production")}
    names.discard(None)
    names.discard("")
    if not names:
        names = {"main", "master", "release", "production"}
    return sorted(names)


def production_branch(cfg: dict) -> str | None:
    return get(cfg, "branches", "production") or None


# ---------------------------------------------------------------- Bash rules

def bash_rules(cfg: dict) -> list[tuple[re.Pattern, str]]:
    branches = "|".join(re.escape(b) for b in protected_branches(cfg))
    rules = [
        (r"\bgit\s+push\b[^|;&]*(?:\s--force\b|\s--force-with-lease\b|\s-f\b|\s\+\S)", "force push rewrites shared history"),
        (rf"\bgit\s+push\b[^|;&]*\s(?:\S+:)?(?:refs/heads/)?(?:{branches})(?:\s|$)", "direct push to a protected branch (use a PR)"),
        (r"\bgit\s+push\b[^|;&]*\s--delete\b|\bgit\s+push\b[^|;&]*\s:\S", "deleting a remote branch"),
        (r"\bgit\s+reset\s+--hard\b", "git reset --hard discards work"),
        (r"\bgit\s+clean\s+-[a-zA-Z]*f", "git clean -f deletes untracked files"),
        (r"\bgh\s+repo\s+(?:delete|archive|rename)\b", "repository delete/archive/rename"),
        (r"\bgh\s+release\s+delete\b", "deleting a GitHub release"),
        (r"\bgh\s+secret\s+(?:delete|remove)\b", "deleting a GitHub secret"),
        (r"\bgh\s+api\b[^|;&]*(?:-X|--method)\s*(?:DELETE|PUT)\b", "GitHub API DELETE/PUT (settings, protection or deletion)"),
        (r"\bvercel\b[^|;&]*\s--prod\b", "Vercel production deploy"),
        (r"\bvercel\s+(?:promote|rollback|remove|rm|domains|dns|alias)\b", "Vercel production/domain change"),
        (r"\bvercel\s+env\s+(?:rm|remove)\b", "removing a Vercel env var"),
        (r"\bsupabase\s+db\s+push\b(?![^|;&]*--(?:dry-run|local)\b)", "supabase db push applies migrations to a remote database"),
        (r"\bsupabase\s+db\s+reset\b[^|;&]*--linked\b", "resetting a linked (remote) database"),
        (r"\bsupabase\s+(?:projects|branches|orgs)\s+delete\b", "deleting a Supabase project/branch"),
        (r"\bterraform\s+(?:apply|destroy)\b|\bpulumi\s+(?:up|destroy)\b", "infrastructure apply/destroy"),
        (r"\bkubectl\s+(?:delete|apply|rollout\s+undo)\b|\bhelm\s+(?:uninstall|upgrade|rollback)\b", "cluster change"),
        (r"\bnpm\s+publish\b|\bpnpm\s+publish\b|\byarn\s+publish\b|\btwine\s+upload\b|\bcargo\s+publish\b", "publishing a package"),
        (r"\brm\s+-[a-zA-Z]*r[a-zA-Z]*f?\s+(?:/|~|\$HOME|\.\.?/?)(?:\s|$)", "recursive delete of a top-level path"),
    ]
    compiled = [(re.compile(p), why) for p, why in rules]
    prod_ref = get(cfg, "integrations", "supabase", "production_project_ref") or ""
    if prod_ref:
        compiled.append((re.compile(re.escape(prod_ref)), "command targets the PRODUCTION Supabase project"))
    for env in get(cfg, "environments", default=[]) or []:
        if not isinstance(env, dict) or env.get("production") is not True:
            continue
        name = str(env.get("name") or "production")
        for pat in env.get("access_patterns") or []:
            try:
                compiled.append((re.compile(str(pat)), f"command reaches the PRODUCTION environment '{name}'"))
            except re.error:
                print(f"dev-team-starter: invalid access pattern {pat!r} for environment {name!r}", file=sys.stderr)
    for extra in get(cfg, "guard", "extra_ask_patterns", default=[]) or []:
        try:
            compiled.append((re.compile(str(extra)), f"matches project guard pattern {extra!r}"))
        except re.error:
            print(f"dev-team-starter: invalid guard pattern {extra!r}", file=sys.stderr)
    return compiled


def scan_text(text: str) -> list[str]:
    hits = []
    for label, pat in SECRET_PATTERNS:
        if pat.search(text):
            hits.append(label)
    return hits


def git(cwd: str, *args: str) -> str:
    try:
        out = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, timeout=20)
        return out.stdout if out.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def added_lines(diff: str) -> tuple[str, list[str]]:
    """Added lines, and the files whose added lines contain a likely secret."""
    lines, files, current = [], [], None
    for line in diff.splitlines():
        if line.startswith("+++ b/"):
            current = line[6:]
        elif line.startswith("+") and not line.startswith("+++"):
            if ENV_TEMPLATE.search(current or ""):
                continue
            lines.append(line[1:])
            if current and current not in files and scan_text(line[1:]):
                files.append(current)
    return "\n".join(lines), files


HEREDOC = re.compile(r"<<-?\s*(['\"]?)(\w+)\1[^\n]*\n.*?\n[ \t]*\2[ \t]*(?=\n|$)", re.S)
# A heredoc fed to one of these is executed as commands or SQL: always check its body.
HEREDOC_RUNS_IT = re.compile(
    r"\b(?:bash|sh|zsh|dash|ksh|fish|pwsh|ssh|sudo|limactl|exec|eval|source"
    r"|psql|mysql|mariadb|sqlite3|mongosh|redis-cli|clickhouse(?:-client)?)\b"
)
# A heredoc fed to an interpreter is checked only when the script can start processes;
# a script that edits text (docs, config) is data, however its strings read.
HEREDOC_INTERPRETER = re.compile(r"\b(?:python[\d.]*|node|deno|bun|ruby|perl|php|osascript)\b")
SPAWNS_PROCESS = re.compile(
    r"\b(?:subprocess|os\.system|os\.popen|os\.exec\w*|os\.spawn\w*|pty\.spawn|child_process"
    r"|exec(?:Sync|File|FileSync)?|spawn(?:Sync)?|Popen|popen|system|Deno\.Command|Bun\.spawn\w*)\s*[.(]"
)
WRITES_FILE = re.compile(r"(?:>>?|\btee\s+(?:-a\s+)?)\s*['\"]?([^\s'\";&|<>]+)")


def without_inert_heredocs(command: str) -> str:
    """Drop heredoc bodies that are data, keep the ones that run.

    Data: written to a file that the command does not run later, a PR/commit body,
    or a script for an interpreter that does not start processes.
    Runs: fed to a shell, ssh, sudo or a database client; an interpreter script that
    starts processes; or a file written here and executed later in the same command.
    """
    def repl(m: re.Match) -> str:
        line_start = command.rfind("\n", 0, m.start()) + 1
        head = command[line_start:m.start()]
        if HEREDOC_RUNS_IT.search(head):
            return m.group(0)
        if HEREDOC_INTERPRETER.search(head) and SPAWNS_PROCESS.search(m.group(0)):
            return m.group(0)
        target = WRITES_FILE.search(head)
        if target:
            name = os.path.basename(target.group(1))
            if name and re.search(rf"(?<![\w.-]){re.escape(name)}(?![\w.-])", command[m.end():]):
                return m.group(0)  # the written file is used later (run, sourced, copied and run): check it
        return "<<HEREDOC"
    return HEREDOC.sub(repl, command)


# ------------------------------------------------- which repository a command uses
# Agents work in git worktrees and reach them with `cd <dir> && git ...` or
# `git -C <dir> ...`, so the hook event's cwd is often not the repository in use.

GIT_VALUE = r"""(?:"[^"]*"|'[^']*'|[^\s"';&|])+"""
GIT_GLOBAL_OPTIONS = re.compile(
    rf"\bgit(?:\s+(?:(?:-C|-c|--git-dir|--work-tree|--namespace)\s+{GIT_VALUE}"
    rf"|--(?:git-dir|work-tree|namespace|exec-path|config-env)={GIT_VALUE}"
    r"|-P|-p|--no-pager|--paginate|--no-optional-locks|--literal-pathspecs|--no-replace-objects))+(?=\s)"
)
GIT_OPTIONS_WITH_VALUE = {"-C", "-c", "--git-dir", "--work-tree", "--namespace"}
PUSH_OPTIONS_WITH_VALUE = {"-o", "--push-option", "--repo", "--receive-pack", "--exec"}
ASSIGNMENT = re.compile(r"([A-Za-z_]\w*)=(.*)", re.S)
SHELL_PREFIXES = {"then", "do", "else", "!", "{", "time", "env", "command", "exec", "sudo", "export", "rtk", "proxy"}


def without_git_options(command: str) -> str:
    """`git -C dir -c k=v push` -> `git push`, so the text rules see the subcommand."""
    return GIT_GLOBAL_OPTIONS.sub("git", command)


def shell_segments(command: str) -> list[list[str]]:
    """Simple commands of a shell line as words; separators and comments inside quotes are text."""
    segments, current, quote, i = [], [], "", 0
    while i < len(command):
        ch = command[i]
        if ch == "\\" and quote != "'":
            current.append(command[i:i + 2])
            i += 2
            continue
        if quote:
            quote = "" if ch == quote else quote
        elif ch in "'\"":
            quote = ch
        elif ch == "#" and (not current or current[-1].isspace()):
            while i < len(command) and command[i] != "\n":
                i += 1
            continue
        elif ch in ";&|\n()":
            segments.append("".join(current))
            current = []
            i += 1
            continue
        current.append(ch)
        i += 1
    segments.append("".join(current))
    words = []
    for segment in segments:
        try:
            words.append(shlex.split(segment))
        except ValueError:  # unbalanced quotes
            words.append(segment.split())
    return [w for w in words if w]


def git_calls(command: str, cwd: str) -> list[tuple[str, str, list[str]]]:
    """(folder, subcommand, arguments) of each git call, following cd, -C and literal variables.

    The folder is "" when it cannot be known yet, e.g. a worktree created earlier in the same line.
    """
    calls, names, here = [], {"HOME": os.path.expanduser("~")}, cwd

    def resolve(path: str, base: str) -> str:
        path = re.sub(r"\$(?:\{(\w+)\}|(\w+))", lambda m: names.get(m.group(1) or m.group(2), m.group(0)), path)
        path = os.path.expanduser(path)
        if not base and not os.path.isabs(path):
            return ""
        path = os.path.normpath(os.path.join(base, path))
        return path if os.path.isdir(path) else ""

    for words in shell_segments(without_inert_heredocs(command)):
        while words and (words[0] in SHELL_PREFIXES or ASSIGNMENT.fullmatch(words[0])):
            match = ASSIGNMENT.fullmatch(words[0])
            if match and "$" not in match.group(2) and "`" not in match.group(2):
                names[match.group(1)] = match.group(2)
            words = words[1:]
        if not words:
            continue
        if words[0] == "cd" and len(words) > 1:
            here = resolve(words[1], here)
            continue
        if os.path.basename(words[0]) != "git":
            continue
        folder, rest = here, words[1:]
        while rest and rest[0].startswith("-"):
            if rest[0] == "-C" and len(rest) > 1:
                folder = resolve(rest[1], folder)
            rest = rest[2:] if rest[0] in GIT_OPTIONS_WITH_VALUE else rest[1:]
        if rest:
            calls.append((folder, rest[0], rest[1:]))
    return calls


def gitleaks_finds(cwd: str, *args: str) -> bool:
    if not shutil.which("gitleaks"):
        return False
    try:
        res = subprocess.run(
            ["gitleaks", "git", *args, "--no-banner", "--redact", "--exit-code", "3", "."],
            cwd=cwd, capture_output=True, text=True, timeout=GITLEAKS_TIMEOUT,
        )
        return res.returncode == 3
    except (OSError, subprocess.SubprocessError):
        return False


def pushed_revisions(folder: str, args: list[str]) -> tuple[str, list[str]]:
    """The remote and the revisions a `git push` sends; nothing for a dry run or a deletion."""
    names, i = [], 0
    while i < len(args):
        arg = args[i]
        if arg in ("-n", "--dry-run", "-d", "--delete"):
            return "", []
        if arg in ("--all", "--branches", "--mirror"):
            names.append("--all")
        elif arg in PUSH_OPTIONS_WITH_VALUE:
            i += 1
        elif not arg.startswith("-") and not re.match(r"\d*[<>]", arg):
            names.append(arg)
        i += 1
    everything = "--all" in names
    names = [n for n in names if n != "--all"]
    remote = names[0] if names else "origin"
    if everything:
        heads = git(folder, "for-each-ref", "--format=%(objectname)", "refs/heads")
        return remote, heads.split()
    sources = [n.lstrip("+").split(":")[0] for n in names[1:]] or ["HEAD"]
    found = [git(folder, "rev-parse", "--verify", "--quiet", "--end-of-options", f"{s}^{{commit}}").strip() for s in sources if s]
    return remote, [f for f in found if f]


def push_secret_check(command: str, cwd: str) -> str | None:
    """CI scans history, so a secret removed in a later commit still fails there: check every unpushed commit."""
    for folder, sub, args in git_calls(command, cwd):
        if sub != "push":
            continue
        folder = folder or cwd
        remote, revisions = pushed_revisions(folder, args)
        if not revisions:
            continue
        known = f"--remotes={remote}" if re.fullmatch(r"[\w.-]+", remote) else "--remotes"
        revisions = sorted(set(revisions))[:20] + ["--not", known]
        if not git(folder, "rev-list", "-n", "1", *revisions).strip():
            continue
        if shutil.which("gitleaks"):
            found = gitleaks_finds(folder, "--log-opts=" + " ".join(revisions))
        else:
            found = bool(scan_text(added_lines(git(folder, "log", "-p", "--unified=0", "--no-color", "--no-ext-diff", *revisions))[0]))
        if found:
            return (
                "likely secret(s) in commits this push would publish, possibly in an earlier commit. "
                "Nothing was pushed. Find them with `gitleaks git . --redact --no-banner "
                f"--log-opts=\"HEAD --not {known}\"`, then push a clean branch under a new name; rotate the secret if it is real."
            )
    return None


def changes_branch(folder: str, args: list[str], home: set[str]) -> bool:
    """Whether a checkout/switch leaves the home branch or brings in another branch's files."""
    before = args[:args.index("--")] if "--" in args else args
    if any(re.match(r"-(?:[bBcCdt]$|-detach|-orphan|-create|-force-create|-track)", a) for a in before):
        return True
    names = [a for a in before if (a == "-" or not a.startswith("-")) and not re.match(r"\d*[<>]", a)]
    if not names or names[0] in home | {"HEAD"}:
        return False
    is_path = "--" not in args and os.path.exists(os.path.join(folder, names[0]))
    return not (is_path and not git(folder, "rev-parse", "--verify", "--quiet", "--end-of-options", names[0]).strip())


def main_checkout_check(command: str, cfg: dict, cwd: str, project_dir: str) -> str | None:
    """Opt-in (guard.protect_main_checkout): services run from the main checkout, so its files must not change branch."""
    if get(cfg, "guard", "protect_main_checkout") is not True:
        return None
    common = ["rev-parse", "--path-format=absolute", "--git-common-dir"]
    home = {production_branch(cfg), get(cfg, "branches", "integration")} - {None, ""}
    for folder, sub, args in git_calls(command, cwd):
        if not folder or sub not in ("checkout", "switch") or not changes_branch(folder, args, home):
            continue
        shared = git(folder, *common).strip()
        if not shared or shared != git(project_dir, *common).strip():
            continue  # another repository
        if git(folder, "rev-parse", "--path-format=absolute", "--git-dir").strip() != shared:
            continue  # a linked worktree
        return (
            f"`git {sub}` in the main checkout, which this project protects because it runs from there. "
            "Read another branch with `git show <ref>:<path>` or `git diff`, or work in a git worktree."
        )
    return None


def is_commit(command: str) -> bool:
    return bool(COMMIT.search(without_inert_heredocs(command)))


def commit_secret_check(command: str, cwd: str) -> str | None:
    if not is_commit(command):
        return None
    folders = [folder or cwd for folder, sub, _ in git_calls(command, cwd) if sub == "commit"] or [cwd]
    for folder in dict.fromkeys(folders):
        reason = staged_secret_check(command, folder)
        if reason:
            return reason
    return None


def staged_secret_check(command: str, cwd: str) -> str | None:
    if not git(cwd, "rev-parse", "--is-inside-work-tree").strip():
        return None
    compound_add = bool(re.search(r"\bgit\s+add\b", without_git_options(without_inert_heredocs(command))))
    diffs = [git(cwd, "diff", "--cached", "--unified=0", "--no-color")]
    if compound_add or re.search(r"\scommit\b[^|;&]*\s-[a-zA-Z]*a", command):
        diffs.append(git(cwd, "diff", "--unified=0", "--no-color"))
    text, files = added_lines("\n".join(diffs))
    hits = scan_text(text)
    staged_names = git(cwd, "diff", "--cached", "--name-only").splitlines()
    env_files = [f for f in staged_names if ENV_FILE.search(f) and not ENV_TEMPLATE.search(f)]
    if gitleaks_finds(cwd, "--staged"):
        hits.append("gitleaks finding")
    if env_files:
        return f"commit includes env file(s) {', '.join(env_files)}; commit only .env.example with names, never values"
    if hits:
        where = f" in {', '.join(files[:5])}" if files else ""
        return f"likely secret(s) in the changes being committed{where}: {', '.join(sorted(set(hits)))}. Remove them, rotate if real, and use env vars."
    return None


def check_bash(command: str, cfg: dict, cwd: str, project_dir: str):
    blocked = (
        main_checkout_check(command, cfg, cwd, project_dir)
        or commit_secret_check(command, cwd)
        or push_secret_check(command, cwd)
    )
    if blocked:
        return "deny", blocked
    # Rules apply to what runs: heredoc bodies that are only data (docs, PR bodies,
    # text-editing scripts) are dropped, so text that mentions a command doesn't ask.
    runs = without_git_options(without_inert_heredocs(command))
    for pat, why in bash_rules(cfg):
        if pat.search(runs):
            return "ask", f"{why}. Needs explicit user approval (team-playbook safety rule)."
    if cfg and get(cfg, "approvals", "agents_commit_feature_branches") is not True:
        if is_commit(command):
            return "ask", "committing is not pre-approved for this project (approvals.agents_commit_feature_branches). Needs the user's yes."
    if get(cfg, "approvals", "agents_push_and_open_prs") is not True:
        if PUSH_OR_PR.search(runs):
            return "ask", "pushing or opening a PR is not pre-approved for this project (approvals.agents_push_and_open_prs). Needs the user's yes."
    if get(cfg, "approvals", "lead_merges_to_integration") is not True:
        if MERGE.search(runs):
            return "ask", "merging is not pre-approved for this project (approvals.lead_merges_to_integration). Needs the user's yes."
    if DB_CLIENT.search(runs):
        if DESTRUCTIVE_SQL.search(runs):
            return "ask", "destructive SQL through a database client. Needs explicit user approval."
    return None


# ---------------------------------------------------------- Write/Edit rules

def check_write(tool_input: dict):
    path = str(tool_input.get("file_path") or tool_input.get("path") or "")
    if ENV_FILE.search(path) and not ENV_TEMPLATE.search(path):
        return "ask", f"writing env file {os.path.basename(path)}; agents must not handle secret values"
    content = ""
    for key in ("content", "new_string"):
        if isinstance(tool_input.get(key), str):
            content += tool_input[key] + "\n"
    for edit in tool_input.get("edits") or []:
        if isinstance(edit, dict) and isinstance(edit.get("new_string"), str):
            content += edit["new_string"] + "\n"
    if content and not ENV_TEMPLATE.search(path):
        hits = scan_text(content)
        if hits:
            return "ask", f"content for {os.path.basename(path)} looks like it contains a secret ({', '.join(hits)})"
    return None


# ----------------------------------------------------------------- MCP rules

COMMIT = re.compile(r"\bgit\b[^|;&]*\bcommit\b")
PUSH_OR_PR = re.compile(r"\bgit\s+push\b|\bgh\s+pr\s+create\b")
MERGE = re.compile(r"\bgh\s+pr\s+merge\b")
READ_ONLY_TOOL = re.compile(r"(?i)^(list|get|search|read|describe|fetch|find|check|query-docs|resolve)")
MCP_ALWAYS_ASK = re.compile(
    r"(?i)(delete|drop|destroy|purge|remove|pause_project|restore_project|reset_branch|merge_branch|"
    r"rollback|promote|domain|dns|confirm_cost|transfer)"
)
MCP_COSTLY_DB = re.compile(r"(?i)(create_project|create_branch)")
DB_SERVER = re.compile(r"(?i)(supabase|postgres|mysql|sql|database|neon|planetscale)")
MCP_DEPLOY = re.compile(r"(?i)deploy")
MCP_DB_WRITE = re.compile(r"(?i)(apply_migration|execute_sql|run_sql|query|sql)")
DB_CLIENT = re.compile(r"(?i)\b(psql|mysql|sqlite3|supabase|pg_restore|prisma|mongosh|sqlcmd|duckdb|turso)\b")
DESTRUCTIVE_SQL = re.compile(
    r"(?i)\b(drop\s+(?:table|schema|database|view|function|policy|index|column)\b|truncate\b|"
    r"alter\s+table\s+\S+\s+drop\b|delete\s+from\s+\S+(?![^;]*\bwhere\b)|disable\s+row\s+level\s+security)"
)


def check_mcp(tool_name: str, tool_input: dict, cfg: dict):
    short = tool_name.split("__")[-1]
    server = tool_name[len("mcp__"):-len(short)] if tool_name.endswith(short) else tool_name
    if READ_ONLY_TOOL.search(short):
        return None
    if MCP_ALWAYS_ASK.search(short):
        return "ask", f"MCP action {short} is destructive, costly or production-facing"
    if MCP_COSTLY_DB.search(short) and DB_SERVER.search(server):
        return "ask", f"MCP action {short} creates a (possibly paid) database resource"
    prod_ref = get(cfg, "integrations", "supabase", "production_project_ref") or ""
    blob = json.dumps(tool_input, ensure_ascii=False)
    if prod_ref and prod_ref in blob and re.search(r"(?i)supabase", tool_name):
        if MCP_DB_WRITE.search(short) or MCP_DEPLOY.search(short):
            return "ask", f"MCP {short} targets the PRODUCTION Supabase project"
    if MCP_DB_WRITE.search(short) and DB_SERVER.search(server):
        sql = " ".join(str(v) for v in tool_input.values() if isinstance(v, str))
        if DESTRUCTIVE_SQL.search(sql):
            return "ask", f"MCP {short} runs destructive SQL"
    if MCP_DEPLOY.search(short) and re.search(r"(?i)vercel", tool_name):
        if re.search(r"(?i)\"?(target|environment)\"?\s*:\s*\"?production", blob) or "--prod" in blob:
            return "ask", "Vercel production deploy via MCP"
    return None


def main() -> int:
    raw = sys.stdin.read()
    try:
        event = json.loads(raw or "{}")
    except ValueError:
        return 0
    tool = str(event.get("tool_name") or "")
    tool_input = event.get("tool_input") or {}
    if not isinstance(tool_input, dict):
        return 0
    project_dir = os.environ.get("CLAUDE_PROJECT_DIR") or event.get("cwd") or os.getcwd()
    cwd = event.get("cwd") or project_dir
    cfg = load_config(project_dir)

    result = None
    if tool == "Bash":
        result = check_bash(str(tool_input.get("command") or ""), cfg, cwd, project_dir)
    elif tool in ("Write", "Edit", "MultiEdit"):
        result = check_write(tool_input)
    elif tool.startswith("mcp__"):
        result = check_mcp(tool, tool_input, cfg)

    if result:
        emit(*result)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:  # fail open, but visibly
        print(f"dev-team-starter guard error (allowed through): {exc}", file=sys.stderr)
        sys.exit(0)
