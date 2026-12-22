#!/usr/bin/env python3
"""Orchestrator ledger hook and helper (the `orchestrator` skill).

Hooks (each reads its JSON from stdin and prints text or JSON for Claude):
  start       SessionStart: print this session's ledger, messages that arrived after it was
              last saved, the user's profile, and the newest entries of sources.md.
  prompt      UserPromptSubmit: save the message to inbox.md, then print, only when something
              changed, the open asks, an OVERDUE line for a late helper and one daily note
              (at most 300 characters). It also tidies the ledger: [done] asks and [review]
              asks older than 24 h move to archive.md; Decisions keep the last 10.
  precompact  PreCompact: tell the compaction summary what an orchestrator must keep.
  subagent    SubagentStart: give the helper rules to every subagent of an orchestrator.
  pretool     PreToolUse, Read and SendUserFile, lead only: a Read of a picture over 1600 px
              reads a downscaled copy instead (macOS sips; elsewhere the original is read), and
              sending a picture the lead never opened is refused.
  posttool    PostToolUse, lead only: count its own hands-on calls since the last prompt; the
              5th gets a reminder to hand the rest to a helper, from the 10th a firmer one.
              Reads never count. It never blocks. It also keeps the "What's running" page honest,
              for the page named on the ledger's Setup line only: after the lead starts a helper or
              session, a reminder to write its row; after a db_write to that page, a warning when a
              sessions/* row changed without a plan/* item, or when a step's time is over 5 minutes
              off. A subagent shares the lead's session_id but carries an agent_id: its writes only
              get the time check.
  stop        Stop: when a row of that page changed this turn and no plan item did, hold the end of
              the turn once (never when stop_hook_active), then start afresh. Without a page line
              it does nothing; nothing else ever holds a reply.

Commands the lead runs:
  init <slug> [title] [--move]   Create ROOT/<slug>/ from the templates (if new) and register
              this session in it. One session, one ledger: --move takes it out of any other
              first. For an existing ledger it then prints the ledger.
  find <words...>                List ledgers whose title, goal or asks match any word.
  inbox [n]                      Print the last n saved messages (default 15).
  late [slug] [--after <min>]    Print OVERDUE lines, or "on time"; --after sleeps first, so it
              can run in the background as a wake-up timer.
  connectors [name]              Whether another session used it in the last 2 h; no name: last use
              of every server.
  anything else                  exits 0 and prints nothing.

ROOT is $ORCH_HOME, or ~/.claude/orchestrators. No network access anywhere in this file.
Every hook fails safe: on any error it prints nothing and exits 0.

Who is an orchestrator: a hook counts a session only when the session_id in its own input is
registered, in the ledger's registration line (<!-- orchestrator-sessions: id id -->, among the
first lines) or in sessions.txt beside it. Environment ids are never trusted in hooks: a
`claude -p` started from an orchestrator's shell inherits them. After /clear or a resume the
start hook registers the new session_id when it can tell for certain which ledger it belongs to.
Every other session gets no output and no file is written, unless the profile switches on one
of the options below.

Optional profile: ROOT/profile.md, free text the user writes. The start hook prints it; its
"## For helpers" section goes to subagents. The hooks also look for these lines in it:
  What's running page: off             No page: the hooks never mention or check it (default: on).
  Track connectors: yes                Log which connectors any session uses (.connectors.json)
                                       and tell the lead to switch off, for the whole account,
                                       the ones no session on this computer used in 2 h.
  Keep connectors on: A, B             Never list these.
  Helper rules in all app sessions: yes   Subagents of every desktop-app session get the helper
                                       rules, so those of sub-sessions get them too.
  Project ledger hint: yes             An unregistered session in a folder that a ledger names
                                       gets one line on how to register.
  Watch folders: ~/code                Where the optional watchdog looks for project ledgers.

Project ledgers: <cwd>/docs/dev/ledger.md with a registration line also counts (print only,
nothing is written in the project). When the project's own .claude settings already print it at
start, only its header, the profile and the sources are printed.
"""
import json
import os
import re
import sys
import time

ROOT = os.path.expanduser(os.environ.get("ORCH_HOME") or "~/.claude/orchestrators")
SKILL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HARD_CAP = 9500   # Claude Code swaps hook output over 10,000 characters for a 2 KB preview
LEDGER_TARGET = 4 * 1024  # the ledger rule: about one page; over it, one short line, never a stop
LEDGER_LIMIT = 30 * 1024  # safety cap that should never be hit
DONE_TAG = re.compile(r"\[done\]", re.I)
REVIEW_TAG = re.compile(r"\[review(?:\s+(\d{4}-\d{2}-\d{2})(?:[ T](\d{2}:\d{2}))?)?\]", re.I)
CLOSED_TAG = re.compile(r"\[(?:done|review[^\]]*|parked|dropped)\]", re.I)  # not counted as open
DUE = re.compile(r"\bdue\s+(\d{1,2}):(\d{2})\b", re.I)          # older ledgers: the late time itself
EXPECT = re.compile(r"\bexpect\s+(\d{1,2}):(\d{2})\b", re.I)    # start + Expected; late 10 min after
GRACE_MIN = 10
REVIEW_HOURS = 24
DECISIONS_KEEP = 10
INBOX_OLD_KEEP = 2000      # lines; never drops a message from the last KEEP_DAYS
KEEP_DAYS = 30
ARCHIVE_MAX = 512 * 1024   # archive.md rolls over to archive-old.md past this
DEBUG_MAX = 1024 * 1024
NEEDS = "Needs you"
NEEDS_HEAD = re.compile(r"Needs\s+\S.*", re.I)  # "Needs you", or any "Needs <name>" in an older ledger
FIRST = ("Asks", "Now", "Next", NEEDS, "Sessions")  # printed first when the ledger doesn't fit
PROMPT_CAP = 300
TITLE_CAP = 60
MSG_CAP = 2000
INBOX_MAX, INBOX_KEEP = 200, 150
HEAD_LINES = 10            # the registration line may sit anywhere in these
HEAD_BYTES = 4096
NOW = float(os.environ.get("ORCH_TEST_NOW") or time.time())  # tests set the clock
TODAY = time.strftime("%Y-%m-%d", time.localtime(NOW))
STAMP = "%Y-%m-%d %H:%M:%S"
# "- 2026-12-14 10:00:00.123 [ab12cd34] | text": the [tag] (first 8 characters of the sending session's id)
# is newer; older lines without it stay valid.
INBOX_LINE = re.compile(r"- \d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}(\.\d{3})?( \[[^\]\s|]{1,8}\])? \| ")
# The prompt hook also runs for automated events; only the user's own messages go in the inbox.
# A message from another session may arrive wrapped as "Another Claude session sent a message:\n<cross-...>".
# A tag counts as automated only when the whole message is that block: text the user pasted plus typed is theirs.
WRAP = r"\s*(?:Another Claude session sent a message:\s*)?"
AUTO_NOTICE = re.compile(WRAP + r"\[SYSTEM NOTIFICATION")
AUTO_TAG = re.compile(WRAP + r"<(task-notification|cross-session-message|side-sessions-event|"
                      r"ci-monitor-event|system-reminder|scheduled-task)\b")
HELPER_RULES = (
    "HELPER RULES (from the orchestrator skill). You are a helper working for another session.\n"
    "1. Never wait for the user and ask them nothing. When you need a decision, take the option you would "
    "recommend, say so as an assumption, keep working, and put the question first in your report.\n"
    "2. Report in the format your brief or agent file gives, result first. Save pictures and long "
    "output as files and give their paths.\n"
    "3. Look at every image you make before you report it.\n"
    "4. Stop every server, app copy and watcher you start. No real-mouse or full-screen automation "
    "while the user may be at the computer.\n"
    "5. Don't commit, push, merge, deploy, message people or delete unless your brief says the user approved it.\n"
    "6. Source, not summary: for every problem a person raised (meeting, message, screenshot) give their exact "
    "words with the time or path, never only a paraphrase. Judge your result against that problem, not the "
    "brief's wording: if an instruction or a recommended option leaves it unfixed, say so in your first line.\n"
    "7. Blocked (hung server, full swap)? Restart what you started once, else report blocked now; never sit "
    "idle. Screenshots: check swap first, 90 s cap each.")
ANSWER_USER = "\nIf the user writes to you here directly, answer them normally."
NO_INBOX_NEW = "inbox is empty (this ledger is new; messages are saved from the next one)."
NO_INBOX = ("inbox is empty. If the user has written to this orchestrator since the ledger was made, this session's "
            "hooks are not running: a session keeps the hooks it started with, so one that was running before "
            "the plugin was installed has none. Tell the user the hooks "
            "may not be running in this session and that restarting the Claude app loads them; keep working "
            "in this session meanwhile.")
INBOX_HEAD = ("# Inbox\n\nEvery message the user sent this orchestrator, saved by the hook "
              f"(first {MSG_CAP} characters each). The ledger's Asks list is the to-do list; "
              "this file is the safety net behind it.\n\n")
PROFILE_CAP = 2000         # profile.md printed at start
PROFILE_MIN = 600          # ... and at least this much, even beside a big ledger
HELPERS_CAP = 800          # its "## For helpers" section, given to subagents
SOURCES_CAP = 2500         # sources.md entries printed after the ledger (newest whole entries first)
PREVIEW_PX = 1600          # pictures larger than this (longest side) are read as a downscaled copy
TAIL_BYTES = 4 * 1024 * 1024  # how much of the transcript the SendUserFile check reads
IMAGE_EXT = (".png", ".jpg", ".jpeg", ".webp", ".gif")
STATUS_ASK = re.compile(
    r"\b(?:status|how much longer|how long|when ready|eta|where are we|what (?:did|have) you (?:build|built))\b"
    r"|\b(?:ready|done|finish(?:ed)?|(?:need|want|have|see) (?:it|this|that))\b[^.?!\n]{0,40}\bnext (?:few )?minutes?\b"
    r"|\b(?:it['\u2019]?s been|it has been|you said) (?:over |about |almost |more than )?\d+ ?(?:min(?:ute)?s?|h(?:ou)?rs?)\b"
    r"|\A\W*(?:(?:ok|okay|please|just)\W+)*make it fast(?:\W+please)?\W*\Z", re.I)  # alone: "make it fast on mobile" is work
STATUS_LINE = ("STATUS ASK: first line = each working helper's real state right now (list_events or its files), "
               "then a clock time: its expect time or the real pace so far. Never the time box.")
OVERDUE_EVERY = 30 * 60    # the prompt hook repeats an OVERDUE line at most every 30 minutes
# Hands-on calls by the lead itself, counted per turn (PostToolUse)
HANDS_TOOLS = ("Bash", "Edit", "Write", "MultiEdit", "NotebookEdit")
SCREEN_TOOL = re.compile(r"^mcp__(?:Claude_Browser|claude-in-chrome|computer-use|Claude_Code_iOS_Simulator|"
                         r"remote-devices)__|screenshot", re.I)  # tool names only: a command is never searched for the word
OWN_FILES = re.compile(r"(?:ledger-hook\.py|ctx\.py|watchdog\.py|/\.claude/orchestrators/|docs/dev/(?:ledger|sources)\.md)")
HANDS_SOFT, HANDS_HARD = 5, 10
# The "What's running" page: its line in the ledger's Setup section
PAGE_LINE = re.compile(r"^- What['\u2019]s running page:[ \t]*(https://\S+).*?\bslug:[ \t]*`?"
                       r"([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})\b.*$", re.M | re.I)
PAGE_WRITE = re.compile(r"^mcp__.+__db_write$")
PAGE_STARTS = ("Agent", "Task", "mcp__ccd_session__start_session")
PAGE_STEP_OFF = 300        # seconds a written step time may be off
PAGE_NOTE_CAP = 700
# Connector use across all sessions (connector switches are account-wide)
CONN_IDLE = 2 * 3600       # off by default: a connector unused this long is to be switched off now
CONN_THROTTLE = 60         # a server's use is written at most once a minute per session
CONN_SETTLE = 600          # a switch applies at the end of its turn: other sessions may read the old state this long
CONN_CORE = {"claude in chrome", "claude-artifacts"}  # never suggested for switching off
CONN_LINE_CAP = 250
CONN_HEAD = ("CONNECTORS: switch off now unless this turn needs it (account-wide, say which; "
             "unused 2 h on this computer): ")
PROMPT_BYTES = 1024        # the whole prompt output, connector line included


# ---------- small helpers ----------

def hook_input():
    try:
        data = json.load(sys.stdin)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def ms(ts):
    """A sortable local time stamp with milliseconds."""
    return time.strftime(STAMP, time.localtime(ts)) + f".{int((ts % 1) * 1000):03d}"


def parse_stamp(stamp):
    try:
        return time.mktime(time.strptime(stamp[:19], STAMP)) + (int(stamp[20:23]) / 1000 if len(stamp) > 20 else 0)
    except (ValueError, OverflowError):
        return None


def read(path):
    with open(path, encoding="utf-8", errors="replace") as fh:
        return fh.read()


def read_head(path):
    with open(path, encoding="utf-8", errors="replace") as fh:
        return fh.read(HEAD_BYTES)


def write(path, text, mode=None):
    """Atomic write with a temp name of its own, so two writers never share one."""
    tmp = f"{path}.{os.getpid()}.{int(time.time() * 1e6) % 10**9}.tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(text)
        if mode is not None:
            os.chmod(tmp, mode)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


class Lock:
    """An exclusive lock on one orchestrator folder (inbox and ledger tidy writes)."""

    def __init__(self, folder):
        self.path = os.path.join(folder, ".lock")
        self.fh = None

    def __enter__(self):
        self.fh = open(self.path, "a")
        try:
            import fcntl
        except ImportError:  # Windows: no lock; writes are still atomic
            return self
        try:
            os.chmod(self.path, 0o600)
        except OSError:
            pass
        deadline = time.time() + 5
        while True:
            try:
                fcntl.flock(self.fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return self
            except BlockingIOError:
                if time.time() > deadline:
                    raise
                time.sleep(0.01)

    def __exit__(self, *exc):
        self.fh.close()  # closing releases the lock
        return False


def short(path):
    home = os.path.expanduser("~")
    return "~" + path[len(home):] if path.startswith(home) else path


def keep_mtime(path, fn):
    """Run fn() (which rewrites path) and put the old time stamp back: tidying is not a save."""
    saved = os.stat(path)
    fn()
    os.utime(path, (saved.st_atime, saved.st_mtime))


# ---------- who is who ----------

def hook_ids(data):
    """In a hook: only this session's own id from the hook input. Never the environment."""
    sid = str(data.get("session_id") or "").strip()
    return [sid] if len(sid) >= 8 else []


def cli_ids():
    """In a command the lead runs from its shell: its session id and the app's stable id."""
    out = []
    for i in (os.environ.get("CLAUDE_CODE_SESSION_ID", ""), os.environ.get("CLAUDE_CODE_HOST_SESSION_ID", "")):
        i = i.strip()
        if len(i) >= 8 and i not in out:
            out.append(i)
    return out


def registered(first_line):
    """Ids on a registration line; spaces, commas or no gaps all work."""
    if "orchestrator-sessions:" not in first_line:
        return []
    tail = first_line.split("orchestrator-sessions:", 1)[1].split("-->", 1)[0]
    return re.findall(r"[A-Za-z0-9_][A-Za-z0-9_-]*", tail)


def reg_line(head):
    """(index, ids) of the registration line among the first lines, or (None, [])."""
    for i, line in enumerate(head.split("\n")[:HEAD_LINES]):
        if "orchestrator-sessions:" in line:
            return i, registered(line)
    return None, []


def sidecar(folder):
    try:
        return read(os.path.join(folder, "sessions.txt")).split()
    except OSError:
        return []


def write_sidecar(folder, ids):
    write(os.path.join(folder, "sessions.txt"), " ".join(ids) + "\n", 0o600)


def folders():
    try:
        names = sorted(os.listdir(ROOT))
    except OSError:
        return []
    return [os.path.join(ROOT, n) for n in names if not n.startswith(".") and os.path.isdir(os.path.join(ROOT, n))]


# ---------- the user's optional profile, and this plugin's name ----------

def profile():
    """ROOT/profile.md without HTML comments, or "" when there is none."""
    try:
        return re.sub(r"<!--.*?-->", "", read(os.path.join(ROOT, "profile.md")), flags=re.S).strip()
    except (OSError, ValueError):
        return ""


def profile_option(key):
    m = re.search(r"^[ \t]*(?:[-*+][ \t]+)?" + re.escape(key) + r"[ \t]*:[ \t]*(\S.*?)[ \t\r]*$", profile(), re.M | re.I)
    return m.group(1) if m else ""


def profile_on(key):
    return bool(re.match(r"(?:yes|on|true)\b", profile_option(key), re.I))


HELPERS_HEAD = re.compile(r"^## For helpers[ \t\r]*$(.*?)(?=^## |\Z)", re.M | re.S | re.I)


def profile_block(cap=None):
    """What the start hook prints of the profile: whole lines, within cap (at most PROFILE_CAP)."""
    text = HELPERS_HEAD.sub("", profile()).strip()
    if not text:
        return ""
    path = short(os.path.join(ROOT, "profile.md"))
    out = [f"PROFILE ({path}): the user's own preferences. They win over the skill's defaults."]
    used = len(out[0])
    for line in text.splitlines():
        if used + len(line) + 1 > (cap or PROFILE_CAP) - 80:
            out.append(f"(cut here: Read {path} for the rest)")
            break
        out.append(line)
        used += len(line) + 1
    return "\n".join(out)


def profile_helpers():
    m = HELPERS_HEAD.search(profile())
    text = m.group(1).strip() if m else ""
    return "\nFROM THE USER'S PROFILE:\n" + text[:HELPERS_CAP] if text else ""


def agent_name(name):
    """A helper's full name, "<plugin>:runner". The plugin's name is read from plugin.json, so
    renaming the plugin needs no change here; a bare name when the skill was copied by hand."""
    try:
        manifest = os.path.join(os.path.dirname(os.path.dirname(SKILL)), ".claude-plugin", "plugin.json")
        return json.loads(read(manifest))["name"] + ":" + name
    except (OSError, ValueError, KeyError, TypeError):
        return name


def helpers_line():
    return f"Helpers: `{agent_name('runner')}`, `{agent_name('designer')}` (always the full name)."


def project_dir(data):
    return str(data.get("cwd") or os.environ.get("CLAUDE_PROJECT_DIR") or "").strip()


def repo_folder(data):
    """docs/dev of the session's project when it holds a repo-local ledger.md, else ''."""
    cwd = project_dir(data)
    if not cwd:
        return ""
    folder = os.path.join(cwd, "docs", "dev")
    return folder if os.path.isfile(os.path.join(folder, "ledger.md")) else ""


def repo_prints_ledger(folder):
    """True when the repo's own .claude settings already print docs/dev/ledger.md at start."""
    claude = os.path.join(os.path.dirname(os.path.dirname(folder)), ".claude")
    for name in ("settings.json", "settings.local.json"):
        try:
            hooks = json.loads(read(os.path.join(claude, name))).get("hooks", {}).get("SessionStart")
        except (OSError, ValueError, AttributeError):
            continue
        if hooks and "docs/dev/ledger.md" in json.dumps(hooks):
            return True
    return False


def scan(match, extra=()):
    """Every orchestrator folder whose ids satisfy match(ids). Cheap: reads only the
    sidecar and the head of each ledger. Items: dict(folder, path, ids, line_ok, state).
    extra: repo-local ledger folders (docs/dev), marked local."""
    hits = []
    for folder in folders() + [f for f in extra if f]:
        path = os.path.join(folder, "ledger.md")
        side = sidecar(folder)
        state, line_ids = "ok", []
        try:
            head = read_head(path)
            if not head.strip():
                state = "empty"
            else:
                _, line_ids = reg_line(head)
        except FileNotFoundError:
            if not side:
                continue
            state = "missing"
        except OSError:
            state = "unreadable"
        ids = line_ids + [i for i in side if i not in line_ids]
        if match(ids):
            try:
                mtime = os.path.getmtime(path)
            except OSError:
                mtime = 0
            hits.append({"folder": folder, "path": path, "ids": ids, "line_ids": line_ids,
                         "line_ok": bool(line_ids), "state": state, "mtime": mtime,
                         "local": folder in extra})
    hits.sort(key=lambda h: -h["mtime"])
    return hits


def matches(ids):
    """Ledger paths this session is registered in (used by init and inbox)."""
    return [h["path"] for h in scan(lambda reg: any(i in reg for i in ids))] if ids else []


def add_ids(hit, new):
    """Register more ids for a ledger, in its line and its sidecar; the ledger keeps its time stamp."""
    path, folder = hit["path"], hit["folder"]
    ids = hit["ids"] + [i for i in new if i not in hit["ids"]]
    write_sidecar(folder, ids)
    if hit["state"] != "ok":
        return
    text = read(path)
    lines = text.split("\n")
    idx, _ = reg_line(text)
    line = "<!-- orchestrator-sessions: " + " ".join(ids) + " -->"
    if idx is None:
        lines.insert(0, line)
    else:
        lines[idx] = line
    keep_mtime(path, lambda: write(path, "\n".join(lines)))


def repair(hit):
    """A ledger found only through sessions.txt lost its registration line: put it back.
    Ids in the line but not in sessions.txt are copied there. Returns a warning or ''."""
    folder = hit["folder"]
    if hit.get("local"):
        return ""  # never write in the project's repo
    try:
        side = sidecar(folder)
        if hit["state"] == "ok" and not hit["line_ok"]:
            add_ids(hit, [])
            return ("NOTE: the ledger's registration line was missing; the hook restored it from sessions.txt. "
                    "Keep the first line when you rewrite the ledger.")
        if hit["line_ok"] and set(hit["line_ids"]) - set(side):
            write_sidecar(folder, hit["ids"])
    except Exception:
        pass
    return ""


def damaged(hit):
    if hit["state"] == "ok":
        return ""
    what = {"missing": "is missing", "empty": "is empty", "unreadable": "can't be read"}[hit["state"]]
    return (f"WARNING: this session's orchestrator ledger {hit['path']} {what}. Its inbox.md and archive.md are "
            "beside it: rebuild the ledger from them before other work.")


def find_hits(data, start=False, local=False):
    """The ledgers this hook's session is registered in. On start after /clear or a resume
    a new session_id is re-registered when the app id or the previous transcript points at
    one ledger (and the project folder matches). local: also the project's docs/dev/ledger.md
    (print-only hooks; it is never re-registered or written)."""
    ids = hook_ids(data)
    if not ids:
        return []
    hits = scan(lambda reg: ids[0] in reg, [repo_folder(data)] if local else ())
    if hits or not start or data.get("source") not in ("clear", "resume", "compact"):
        return hits
    host = os.environ.get("CLAUDE_CODE_HOST_SESSION_ID", "").strip()
    tpath = str(data.get("transcript_path") or "")
    tdir = os.path.dirname(tpath) if tpath else ""
    if not tdir or not os.path.isdir(tdir):
        return []  # no transcript to check the project folder against: never guess

    def in_project(reg):
        return any(os.path.exists(os.path.join(tdir, r + ".jsonl")) for r in reg)

    found = []
    if data.get("source") == "clear":
        if len(host) >= 8:
            found = [h for h in scan(lambda reg: host in reg) if in_project(h["ids"])]
        if len(host) < 8:
            # the terminal has no app id: the session cleared a moment ago left its transcript here.
            # Any other recent session in this folder makes it a guess, so then nothing is attached.
            recent = set()
            for name in os.listdir(tdir):
                full = os.path.join(tdir, name)
                if name.endswith(".jsonl") and full != tpath and NOW - os.path.getmtime(full) < 1800:
                    recent.add(name[:-6])
            found = scan(lambda reg: bool(recent) and recent <= set(reg))
    else:
        # a resume or compaction under a new id carries the old session's history in its transcript
        try:
            with open(tpath, encoding="utf-8", errors="replace") as fh:
                head = fh.read(65536)
        except OSError:
            return []
        # only the transcript's own sessionId fields: a helper session may mention the lead's id in its text
        old = set(re.findall(r'"sessionId":\s*"([^"]{8,})"', head))
        found = [h for h in scan(lambda reg: bool(old & set(reg))) if in_project(h["ids"])]
    if len(found) != 1:
        return []
    add_ids(found[0], ids)
    found[0]["ids"] = found[0]["ids"] + ids
    return found


CLAIM = {}  # the dedupe marker this call won; main() marks it done after printing, or removes it on a crash
PREVIEW_WAIT = 8.5     # ... and while the winner makes a downscaled picture (at most 8 s)
WAIT_FOR_WINNER = 2.0  # how long a doubled call waits for the winner to print before printing itself


def winner_failed(mark, wait):
    """A doubled call lost the race: wait for the winner. "gone" when it crashed (it removed its
    marker), "stuck" when it never finished within wait seconds, False when it printed."""
    end = time.time() + wait
    while time.time() < end:
        try:
            if read(mark) == "done":
                return False
        except OSError:
            return "gone"  # the winner removed its marker: it failed
        time.sleep(0.02)
    return "stuck"


def first_call(cmd, data, wait=WAIT_FOR_WINNER):
    """False when the identical hook call already ran (the same hook registered twice, or two
    copies of the plugin loaded). Keyed on prompt_id when there is one (window 60 s), otherwise on
    the input (3 s). The tool hooks add the tool call's own id, so every call still counts; without
    that id two equal calls can't be told from a doubled one, and nothing is held back.
    The marker counts only once the winner has printed: if it crashes, the other call prints.
    Runs only for registered sessions, so other sessions write nothing."""
    if os.environ.get("ORCH_NO_DEDUPE"):
        return True
    try:
        import zlib
        pid = data.get("prompt_id")
        key = json.dumps([cmd, data.get("session_id"), data.get("source"), pid or data.get("prompt"),
                          data.get("agent_id"), data.get("trigger")], sort_keys=True, default=str)
        window = 60 if pid else 3
        if cmd in ("pretool", "posttool"):
            call = data.get("tool_use_id")
            if not call:
                return True
            key, window = key + str(call), 60
        folder = os.path.join(os.environ.get("TMPDIR") or os.environ.get("TEMP") or "/tmp",
                              f"orch-hook-{getattr(os, 'getuid', lambda: 0)()}")
        os.makedirs(folder, mode=0o700, exist_ok=True)
        crc = zlib.crc32(key.encode())
        mark = os.path.join(folder, f"{crc:08x}-{len(key)}")
        for _ in range(3):
            try:  # creating the marker is atomic, so two hooks started together can't both win
                os.close(os.open(mark, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
                CLAIM["mark"] = mark
                break
            except FileExistsError:
                try:
                    fresh = time.time() - os.path.getmtime(mark) < window
                except OSError:
                    continue  # the winner just removed it: claim again
                failed = winner_failed(mark, wait) if fresh else "old"
                if not failed:
                    return False
                if failed != "gone":  # an old or stuck marker: clear it and claim again
                    try:
                        os.remove(mark)
                    except OSError:
                        pass
        if crc % 16 == 0:  # now and then, clear old markers, all of them
            for name in os.listdir(folder):
                old = os.path.join(folder, name)
                if time.time() - os.path.getmtime(old) > 600:
                    os.remove(old)
    except Exception:
        pass
    return True


# ---------- ledger reading ----------

def section(text, name):
    m = re.search(r"^## " + re.escape(name) + r"\b.*?$(.*?)(?=^## |\Z)", text, re.M | re.S)
    return m.group(1) if m else ""


def needs_section(text):
    """The open decisions: "## Needs you", or "## Needs <name>" in an older ledger."""
    return "".join(re.findall(r"^## Needs[ \t]+\S[^\n]*$(.*?)(?=^## |\Z)", text, re.M | re.S | re.I))


def open_asks(text):
    asks = []
    for line in section(text, "Asks").splitlines():
        if line[:1] in (" ", "\t"):
            continue  # sub-bullets and notes under an ask are not asks
        m = re.match(r"(?:[-*+]|\d+[.)])\s+(.+)", line.strip())
        if not m:
            continue
        body = m.group(1)
        if CLOSED_TAG.search(body):
            continue  # [review] and [done] are not open work
        t = re.match(r"\*\*(.+?)\*\*", body)
        asks.append((t.group(1).rstrip(":") if t else body)[:TITLE_CAP])
    return asks


def overdue(text):
    """(title, label) of each Sessions line that is still working past its late time.
    `expect HH:MM` (start + the brief's Expected) is late GRACE_MIN minutes after it;
    an older `due HH:MM` is late at that time. A time up to 12 hours ahead counts as not yet
    late (so 00:20 at 23:50 is not late)."""
    out = []
    now = time.localtime(NOW)
    now_min = now.tm_hour * 60 + now.tm_min
    for line in section(text, "Sessions").splitlines():
        s = line.strip()
        if not re.match(r"(?:[-*+]|\d+[.)])\s+", s) or not re.search(r"\bworking\b", s, re.I) or DONE_TAG.search(s):
            continue
        m, grace, word = EXPECT.search(s), GRACE_MIN, "expected"
        if not m:
            m, grace, word = DUE.search(s), 0, "due"
        if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
            continue
        late = (now_min - (int(m.group(1)) * 60 + int(m.group(2)) + grace)) % 1440
        if 0 < late <= 720:
            t = re.search(r"\[([^\]]+)\]", s)
            title = t.group(1) if t else re.sub(r"^(?:[-*+]|\d+[.)])\s+", "", s).split(" · ")[0]
            out.append((title[:TITLE_CAP], f"{word} {int(m.group(1)):02d}:{m.group(2)}"))
    return out


def overdue_line(title, label):
    return (f"OVERDUE: {title} ({label}). Look now (list_events or its files): if it waits on a question "
            "or a hung server, answer or stop it and finish its job from what it wrote.")


WATCH_TAG = "watchdog"  # inbox lines the stall watchdog (scripts/watchdog.py) appends


def alert_folder(hit):
    """Where the watchdog appends its lines for this ledger: the ledger's own folder, or for a
    repo-local ledger a folder under ROOT/.watchdog/local (nothing is ever written in a repo)."""
    if not hit.get("local"):
        return hit["folder"]
    key = re.sub(r"[^A-Za-z0-9]+", "-", short(hit["folder"])).strip("-")[-80:] or "repo"
    return os.path.join(ROOT, ".watchdog", "local", key)


def watchdog_news(folder):
    """Watchdog lines appended since this was last called (the prompt hook prints them once)."""
    lines = [parse_inbox(l) for l in inbox_lines(folder)]
    lines = [(stamp, text) for stamp, text, tag in lines if tag == WATCH_TAG]
    if not lines:
        return []
    mark = os.path.join(folder, ".watchdog-seen")
    try:
        seen = read(mark).strip()
    except OSError:
        seen = ""
    new = [text for stamp, text in lines if stamp > seen]
    if new:
        try:
            write(mark, lines[-1][0])
        except OSError:
            pass
    return new


def inbox_file(folder):
    return os.path.join(folder, "inbox.md")


def inbox_lines(folder):
    try:
        return [l for l in read(inbox_file(folder)).splitlines() if INBOX_LINE.match(l)]
    except OSError:
        return []


def from_user(prompt):
    text = str(prompt or "").strip()
    if not text:
        return True  # an image-only message: saved as [image]
    if AUTO_NOTICE.match(text):
        return False
    m = AUTO_TAG.match(text)
    return not (m and text.endswith(f"</{m.group(1)}>"))


def parse_inbox(line):
    """(stamp with milliseconds, text, session tag or "") of one inbox line."""
    head, _, text = line.partition(" | ")
    stamp, _, tag = head[2:].partition(" [")
    return (stamp if len(stamp) > 19 else stamp + ".000"), text, tag.rstrip("]")


def save_message(folder, prompt, prompt_id=None, session_id=""):
    """Append the user's message under the folder lock; rotate old lines to inbox-old.md.
    The line names the session it came from: the first 8 characters of its id."""
    text = " ".join(str(prompt or "").split()) or "[image or empty message]"
    tag = re.sub(r"[^0-9A-Za-z-]", "", str(session_id or ""))[:8]
    if len(text) > MSG_CAP:
        text = text[:MSG_CAP] + " …"
    with Lock(folder):
        lines = inbox_lines(folder)
        last = parse_inbox(lines[-1]) if lines else None
        if not prompt_id and last and last[1] == text and last[2] in ("", tag):
            then = parse_stamp(last[0])
            if then is not None and NOW - then < 5:
                return  # no prompt id and the same text within seconds: the hook ran twice
        lines.append(f"- {ms(time.time())}{f' [{tag}]' if tag else ''} | {text}")
        if len(lines) > INBOX_MAX:
            old, lines = lines[:-INBOX_KEEP], lines[-INBOX_KEEP:]
            old_path = os.path.join(folder, "inbox-old.md")
            kept = read(old_path).splitlines() if os.path.exists(old_path) else []
            write(old_path, "\n".join(trim_old(kept + old)) + "\n", 0o600)
        write(inbox_file(folder), INBOX_HEAD + "\n".join(lines) + "\n", 0o600)


def trim_old(lines):
    """At most INBOX_OLD_KEEP lines, but never a message from the last KEEP_DAYS days."""
    if len(lines) <= INBOX_OLD_KEEP:
        return lines
    cutoff = ms(NOW - KEEP_DAYS * 86400)
    drop = len(lines) - INBOX_OLD_KEEP
    out = []
    for line in lines:
        if drop and not (INBOX_LINE.match(line) and parse_inbox(line)[0] >= cutoff):
            drop -= 1
            continue
        out.append(line)
    return out


def unsaved(path):
    """Messages that arrived after the ledger was last saved (shown at start, for memory)."""
    try:
        saved = ms(os.path.getmtime(path))
    except OSError:
        return []
    return [l for l in inbox_lines(os.path.dirname(path)) if parse_inbox(l)[0] > saved]


def kb(size):
    return f"{size / 1024:.1f}".rstrip("0").rstrip(".")


# ---------- hooks ----------

REGISTER_HINT = ("If you are this project's orchestrator, register this session in the ledger's "
                 "orchestrator-sessions line.")


def names_folder(data):
    """True when the project has docs/dev/ledger.md or an orchestrator ledger's first lines name its folder."""
    if repo_folder(data):
        return True
    cwd = project_dir(data).rstrip("/")
    if len(cwd) < 2:
        return False
    for folder in folders():
        try:
            head = read_head(os.path.join(folder, "ledger.md"))
        except OSError:
            continue
        if re.search(re.escape(cwd) + r"(?![\w.-])", head):
            return True
    return False


def cmd_start():
    data = hook_input()
    hits = find_hits(data, start=True, local=True)
    if not hits:
        # never helper rules here. CLAUDE_CODE_CHILD_SESSION=1 is set for top-level leads too.
        if profile_on("Project ledger hint") and names_folder(data) and first_call("start", data):
            print(REGISTER_HINT)
        return
    if not first_call("start", data):
        return
    text = start_output(hits, data.get("source"))
    print(text)
    if CONN_HEAD in text:  # said at start: the prompt hook waits 2 h before it says it again
        try:
            conn_told(alert_folder(hits[0]), str(data.get("session_id") or ""), mark=True)
        except Exception:
            pass


def start_output(hits, source):
    hit = hits[0]
    if len(hits) > 1:
        paths = ", ".join(h["path"] for h in hits)
        return ("WARNING: this session is registered in more than one orchestrator ledger: " + paths
                + ". No ledger is printed, so you don't act on the wrong one. Read the right one now, then run "
                  "`ledger-hook.py init <slug> --move` to keep only that one.")
    bad = damaged(hit)
    if bad:
        return bad
    note = repair(hit)
    text = read(hit["path"])
    if hit.get("local") and repo_prints_ledger(hit["folder"]):
        return ledger_output(hit["path"], text, source, [], note, body=False)
    return ledger_output(hit["path"], text, source, unsaved(hit["path"]), note)


def ledger_output(path, text, source, new, note="", body=True):
    """What the start hook (and init, for a late-registered lead) prints: the ledger
    and the user's messages that arrived after it was last saved, within HARD_CAP."""
    out = [f"ORCHESTRATOR LEDGER ({short(path)}). Rules: the `orchestrator` skill; invoke it if not loaded. "
           + helpers_line()]
    if note:
        out.append(note)
    if source == "compact":
        out.append("THIS ORCHESTRATOR JUST COMPACTED. Keep going in this session and continue from Next; the ledger is "
                   "below. Don't re-read the whole skill, don't re-show open cards, don't hand over or ask "
                   "for a new session. Add any listed message's asks in your end-of-turn ledger edit.")
    for title, due in overdue(text):
        out.append(overdue_line(title, due))
    conn = connectors_line()
    if conn:
        out.append(conn)
    if new:
        more = f" (+{len(new) - 4} older in inbox.md)" if len(new) > 4 else ""
        out.append(f"MESSAGES FROM THE USER SINCE THE LEDGER WAS LAST SAVED: {len(new)}{more}. "
                   "Add any ask missing from Asks in your end-of-turn ledger edit:")
        out.extend(l[:240] + (" …" if len(l) > 240 else "") for l in new[-4:])
    size = len(text.encode("utf-8"))
    if size > LEDGER_LIMIT:
        out.append(f"Ledger is {kb(size)} KB, over the 30 KB limit: in your next ledger edit, "
                   "move finished items to archive.md.")
    elif size > LEDGER_TARGET:
        out.append(f"Ledger is {kb(size)} KB (aim: about 4 KB): shorten it in your next end-of-turn edit; "
                   "don't stop for it.")
    out.append("")
    head = "\n".join(out)[:3000]
    sources = sources_block(path)
    # when space is short the profile shrinks before the ledger does: its file can be read any time
    left = HARD_CAP - len(head) - len(sources) - (len(text) if body else 0) - 6
    src = "\n\n".join(b for b in (profile_block(min(PROFILE_CAP, max(PROFILE_MIN, left))), sources) if b)
    if not body:  # the project's own hook prints the ledger: don't print it twice
        return (head + "The ledger itself is printed by the project's own start hook.\n"
                + ("\n" + src if src else "")).rstrip("\n")
    room = HARD_CAP - len(src) - (2 if src else 0)
    if len(head) + 1 + len(text) <= room:
        body = head + "\n" + text
    else:
        # the ledger part gets what the header leaves; its Read line is always last and never cut
        body = head + "\n" + ledger_first(path, text, size, room - len(head) - 1)
    return body + ("\n\n" + src if src else "")


def sources_path(path):
    return os.path.join(os.path.dirname(path), "sources.md")


def sources_block(path):
    """The newest whole entries of sources.md (one '## ' section per ask), within SOURCES_CAP,
    so the user's words, meeting quotes and picture paths come back after every compaction."""
    sp = sources_path(path)
    try:
        text = read(sp)
    except OSError:
        return ""
    entries = [e for e in re.split(r"\n(?=## )", text) if e.startswith("## ")]
    entries = [e for e in entries if not CLOSED_TAG.search(e.split("\n", 1)[0])]
    if not entries:
        return ""
    head = (f"SOURCES ({short(sp)}): word for word. Brief from these and re-read the entry before you answer "
            "a helper or accept changed wording; never from a summary.")
    tail = ""
    shown = []
    used = len(head) + 1
    for e in reversed(entries):
        e = e.strip()
        if used + len(e) + 2 > SOURCES_CAP - 120:
            break
        shown.insert(0, e)
        used += len(e) + 2
    left = len(entries) - len(shown)
    if left:
        tail = f"\n(+{left} older entr{'y' if left == 1 else 'ies'} in {short(sp)}: Read before acting on them.)"
    if not shown:
        return head + f"\n({len(entries)} entries, each too long to print: Read {short(sp)}.)"
    return head + "\n" + "\n\n".join(shown) + tail


def review_stamp(m):
    """When a [review] tag was stamped (epoch seconds), or None for a bare [review]."""
    if not m.group(1):
        return None
    try:
        return time.mktime(time.strptime(m.group(1) + " " + (m.group(2) or "00:00"), "%Y-%m-%d %H:%M"))
    except (ValueError, OverflowError):
        return None


def tidy(path, text):
    """Keep the ledger short without the lead's help, in one write:
    - Asks tagged [done] move to archive.md, whole;
    - a bare [review] gets today's stamp, [review <stamp>] older than 24 h moves to archive.md;
    - Decisions keep their last DECISIONS_KEEP lines; older ones move to archive.md.
    The ledger keeps its time stamp, so unsaved messages stay listed at start."""
    keep, done, closed, sec, changed = [], [], [], None, False
    bullet = re.compile(r"\s*(?:[-*+]|\d+[.)])\s+")
    for line in text.split("\n"):
        m = re.match(r"## (.+?)\s*$", line)
        if m:
            sec = m.group(1)
        elif sec == "Asks" and bullet.match(line) and line[:1] not in (" ", "\t"):
            if DONE_TAG.search(line):
                done.append(line.strip())
                continue
            r = REVIEW_TAG.search(line)
            if r:
                when = review_stamp(r)
                if when is None:
                    line = line[:r.start()] + f"[review {time.strftime('%Y-%m-%d %H:%M', time.localtime(NOW))}]" + line[r.end():]
                    changed = True
                elif NOW - when >= REVIEW_HOURS * 3600:
                    closed.append(line.strip() + f" (closed by the hook: {REVIEW_HOURS} h in review, no objection)")
                    continue
        keep.append(line)
    decisions = [i for i, l in enumerate(keep) if bullet.match(l) and in_section(keep, i, "Decisions")]
    old_dec = set(decisions[:-DECISIONS_KEEP]) if len(decisions) > DECISIONS_KEEP else set()
    moved_dec = [keep[i].strip() for i in sorted(old_dec)]
    keep = [l for i, l in enumerate(keep) if i not in old_dec]
    if not (done or closed or moved_dec or changed):
        return text
    folder = os.path.dirname(path)
    with Lock(folder):
        if read(path) != text:
            return text  # the lead saved meanwhile: tidy next time
        arch = os.path.join(folder, "archive.md")
        try:
            if os.path.getsize(arch) > ARCHIVE_MAX:
                os.replace(arch, os.path.join(folder, "archive-old.md"))
        except OSError:
            pass
        old = read(arch) if os.path.exists(arch) else ""
        add = []
        for head, items in ((f"## {TODAY}: done asks (moved by the hook)", done + closed),
                            (f"## {TODAY}: older decisions (moved by the hook)", moved_dec)):
            if items:
                if head not in old and head not in "\n".join(add):
                    add.append(head)
                add.extend(items)
        if add:
            with open(arch, "a", encoding="utf-8") as fh:
                fh.write(("" if old.endswith("\n") or not old else "\n") + ("\n" if old else "") + "\n".join(add) + "\n")
        new = "\n".join(keep)
        keep_mtime(path, lambda: write(path, new))
    return new


def in_section(lines, i, name):
    for l in reversed(lines[:i]):
        m = re.match(r"## (.+?)\s*$", l)
        if m:
            return m.group(1) == name
    return False


def split_sections(text):
    """(preamble lines, [(name, lines incl. the ## heading)]) of a ledger."""
    pre, secs = [], []
    for line in text.splitlines():
        m = re.match(r"## (.+?)\s*$", line)
        if m:
            secs.append((m.group(1), [line]))
        elif secs:
            secs[-1][1].append(line)
        else:
            pre.append(line)
    return pre, secs


def ledger_first(path, text, size, budget):
    """A ledger too big for one hook output: the parts needed for acting first, whole lines
    only, then one line saying where the rest is (always printed, never cut)."""
    pre, secs = split_sections(text)
    order = [s for f in FIRST for s in secs if (NEEDS if NEEDS_HEAD.fullmatch(s[0]) else s[0]) == f]
    names = {s[0] for s in order}
    rest = [s[0] for s in secs if s[0] not in names]
    shown, partial, full = [], [], True
    lines = [l for l in pre if l.startswith("<!--") or l.startswith("# ")][:2]
    page = None if page_off() else page_of(text)
    if page:  # Setup is left out here, but the page must never be lost: a lead without it would publish another
        lines.append(page[2])
    tail_len = 120 + len(path) + sum(len(n) + 2 for n in rest) + sum(len(s[0]) + 24 for s in order)
    used = 0

    def add(line):
        nonlocal used
        if used + len(line) + 1 > budget - tail_len:
            return False
        shown.append(line)
        used += len(line) + 1
        return True

    for line in lines:
        if not add(line):
            full = False
            break
    for name, body in order:
        if not full:
            partial.append(name)
            continue
        add("")
        for line in body:
            if not add(line):
                full = False
                partial.append(name + " (from where it stops)")
                break
    left = [n for n in rest] + partial
    shown.append("")
    shown.append(f"Ledger is {kb(size)} KB; the rest ({', '.join(left)}) is in "
                 f"{path}: Read it before acting on anything those sections cover.")
    return "\n".join(shown)


def cmd_prompt():
    data = hook_input()
    hits = find_hits(data)
    if not hits:
        # a repo-local lead gets only the watchdog's lines (kept outside the repo)
        local = [h for h in find_hits(data, local=True) if h.get("local")]
        if not local:
            return
        reset_hands(alert_folder(local[0]))
        if not first_call("prompt", data):
            return
        news = watchdog_news(alert_folder(local[0]))
        print_prompt(news, alert_folder(local[0]), data)
        return
    reset_hands(hits[0]["folder"])  # a new turn: the lead's hands-on count starts again
    if not first_call("prompt", data):
        return
    prompt = data.get("prompt", "")
    out, saved = [], True
    if "prompt" in data and from_user(prompt):
        for h in hits:  # registered twice by mistake: save in both, lose nothing
            try:
                save_message(h["folder"], prompt, data.get("prompt_id"), data.get("session_id"))
            except Exception:
                saved = False
    try:
        debug_log(hits[0]["folder"], data)
    except Exception:
        pass
    if not saved:
        out.append("Inbox save failed: put the user's asks in the ledger yourself this turn.")
    hit = hits[0]
    if len(hits) > 1:
        out.append("WARNING: registered in several ledgers; run init <slug> --move.")
    bad = damaged(hit)
    if bad:
        out.append(bad)
        print("\n".join(out)[:PROMPT_CAP])
        return
    repair(hit)
    path = hit["path"]
    text = read(path)
    try:
        text = tidy(path, text)
    except Exception:
        pass
    folder = hit["folder"]
    try:
        out[:0] = watchdog_news(folder)
    except Exception:
        pass
    asks = open_asks(text)
    line = f"OPEN ASKS ({len(asks)}): " + "; ".join(reversed(asks)) if asks else ""
    if len(line) > 140:
        line = line[:138].rstrip() + " …"
    if changed_marker(os.path.join(folder, ".asks"), line):
        if line:
            out.append(line)
    if "prompt" in data and from_user(prompt) and STATUS_ASK.search(prompt[:400]):
        out.insert(0, STATUS_LINE)
    out.extend(overdue_due(folder, text))
    size = len(text.encode("utf-8"))
    if size > LEDGER_LIMIT:
        out.append("Over 30 KB: move done items to archive.md.")
    m = re.search(r"Pruned:\s*(\d{4}-\d{2}-\d{2})", text)
    if (not m or m.group(1) < TODAY) and first_today(folder):
        out.append("New day (once): one ask to archive finished sessions, get_usage once, set Pruned: " + TODAY + "."
                   + (f" Ledger {kb(size)} KB, aim 4." if LEDGER_TARGET < size <= LEDGER_LIMIT else ""))
    print_prompt(out, folder, data)


def changed_marker(mark, value):
    """True when value differs from what the marker holds (and store it)."""
    try:
        if os.path.exists(mark) and read(mark) == value:
            return False
        write(mark, value)
    except OSError:
        pass
    return True


def overdue_due(folder, text):
    """OVERDUE lines for the prompt hook: each late helper at most every 30 minutes."""
    late = overdue(text)
    if not late:
        return []
    mark = os.path.join(folder, ".overdue")
    seen = {}
    try:
        for l in read(mark).splitlines():
            k, _, t = l.rpartition(" ")
            seen[k] = float(t)
    except (OSError, ValueError):
        pass
    out, keep = [], {}
    for title, due in late:
        k = f"{title}|{due}".replace(" ", "_")
        if NOW - seen.get(k, 0) >= OVERDUE_EVERY:
            out.append(overdue_line(title, due))
            keep[k] = NOW
        else:
            keep[k] = seen[k]
    if out:
        try:
            write(mark, "".join(f"{k} {t}\n" for k, t in keep.items()))
        except OSError:
            pass
    return out


def debug_log(folder, data):
    debug = os.path.join(folder, "debug-stdin")
    if os.path.exists(debug):  # touch this file to log raw hook input for troubleshooting
        log = debug + ".log"
        if os.path.exists(log) and os.path.getsize(log) > DEBUG_MAX:
            with open(log, encoding="utf-8", errors="replace") as fh:
                fh.seek(os.path.getsize(log) - DEBUG_MAX // 2)
                tail = fh.read()
            write(log, tail[tail.find("\n") + 1:], 0o600)
        with open(log, "a", encoding="utf-8") as fh:
            fh.write(ms(NOW) + " " + json.dumps(data)[:3000] + "\n")


def first_today(folder):
    """True once per day per ledger (marker file .newday beside it)."""
    mark = os.path.join(folder, ".newday")
    try:
        if os.path.exists(mark) and read(mark).strip() == TODAY:
            return False
        write(mark, TODAY + "\n")
    except OSError:
        pass
    return True


def cmd_precompact():
    data = hook_input()
    hits = find_hits(data, local=True)
    if not hits or not first_call("precompact", data):
        return
    print(f"This session is an orchestrator; its ledger {short(hits[0]['path'])} is reprinted after compaction, so "
          "don't copy it into the summary. Keep only what isn't in the ledger yet: asks or decisions from "
          "the user since its last save, what is in flight right now, and what you were about to do. For an ask in "
          "flight, keep their exact words and any meeting quote unparaphrased, unless sources.md beside the "
          "ledger already holds them (it is reprinted too). Say the next step is to "
          "continue from Next.")


def image_size(path):
    """(width, height) of a PNG or JPEG from its header, or None. No libraries needed."""
    with open(path, "rb") as fh:
        head = fh.read(32)
        if head[:8] == b"\x89PNG\r\n\x1a\n" and head[12:16] == b"IHDR":
            return int.from_bytes(head[16:20], "big"), int.from_bytes(head[20:24], "big")
        if head[:2] != b"\xff\xd8":
            return None
        fh.seek(2)
        while True:
            m = fh.read(4)
            if len(m) < 4 or m[0] != 0xFF:
                return None
            size = int.from_bytes(m[2:4], "big")
            if 0xC0 <= m[1] <= 0xCF and m[1] not in (0xC4, 0xC8, 0xCC):
                b = fh.read(5)
                return int.from_bytes(b[3:5], "big"), int.from_bytes(b[1:3], "big")
            fh.seek(size - 2, 1)


def preview_for(folder, path):
    """A downscaled copy of a big picture (macOS sips), made once; None if it can't be made."""
    import hashlib
    import shutil
    import subprocess
    st = os.stat(path)
    key = hashlib.sha1(f"{os.path.abspath(path)}|{st.st_mtime}|{st.st_size}".encode()).hexdigest()[:10]
    base = os.path.splitext(os.path.basename(path))[0][:60]
    out_dir = os.path.join(folder, ".previews")
    out = os.path.join(out_dir, f"{base}-{key}.png")
    if os.path.exists(out):
        return out
    tool = os.environ.get("ORCH_SIPS") or "sips"
    if not shutil.which(tool):
        return None  # not macOS: the original is read
    os.makedirs(out_dir, exist_ok=True)
    subprocess.run([tool, "-Z", str(PREVIEW_PX), "-s", "format", "png", path, "--out", out],
                   capture_output=True, timeout=8)
    return out if os.path.exists(out) else None


def mark_seen(folder, path):
    try:
        with open(os.path.join(folder, ".previews", "seen.txt"), "a", encoding="utf-8") as fh:
            fh.write(os.path.abspath(path) + "\n")
    except OSError:
        pass


def seen_list(folder):
    try:
        return set(read(os.path.join(folder, ".previews", "seen.txt")).splitlines())
    except OSError:
        return set()


def deny(reason):
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                             "permissionDecisionReason": reason}}))


def opened_in_transcript(tpath, files, seen=()):
    """The files (or their previews) never Read in the last TAIL_BYTES of the transcript.
    None when the transcript can't be read (then nothing is refused)."""
    try:
        with open(tpath, "rb") as fh:
            fh.seek(max(0, os.path.getsize(tpath) - TAIL_BYTES))
            tail = fh.read().decode("utf-8", "replace")
    except OSError:
        return None
    reads = set(re.findall(r'"name":\s*"Read",\s*"input":\s*\{\s*"file_path":\s*"([^"]+)"', tail))
    prevs = {os.path.splitext(os.path.basename(r))[0] for r in reads if os.sep + ".previews" + os.sep in r}
    missing = []
    for f in files:
        stem = os.path.splitext(os.path.basename(f))[0][:60]
        if f in reads or os.path.abspath(f) in seen or any(p.startswith(stem + "-") for p in prevs):
            continue
        missing.append(f)
    return missing


def cmd_pretool():
    data = hook_input()
    if data.get("agent_id"):  # helpers keep full-size pictures for zoomed checks
        return
    tool = data.get("tool_name") or ""
    if tool not in ("Read", "SendUserFile"):
        return
    hits = find_hits(data)
    if not hits:
        return
    folder = hits[0]["folder"]
    inp = data.get("tool_input") or {}
    if tool == "Read":
        path = str(inp.get("file_path") or "")
        if not path.lower().endswith(IMAGE_EXT) or os.sep + ".previews" + os.sep in path or not os.path.isfile(path):
            return
        dims = image_size(path)
        if not dims or max(dims) <= PREVIEW_PX or not first_call("pretool", data, PREVIEW_WAIT):
            return
        prev = preview_for(folder, path)
        if prev:
            # no extra round trip: the same Read silently gets the small copy
            mark_seen(folder, path)
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "allow",
                                                     "updatedInput": dict(inp, file_path=prev)}}))
        return
    files = inp.get("files") or []
    files = [str(f) for f in (files if isinstance(files, list) else [files])]
    pics = [f for f in files if f.lower().endswith(IMAGE_EXT)]
    if not pics or not first_call("pretool", data):
        return
    missing = opened_in_transcript(str(data.get("transcript_path") or ""), pics, seen_list(folder))
    if missing:
        deny("Not sent: Read " + ", ".join(missing) + " first, quote every customer-facing line on it in your "
             "message, then send again.")


# ---------- PostToolUse: hands-on calls and connector use ----------

def hands_file(folder):
    return os.path.join(folder, ".handson")


def reset_hands(folder):
    try:
        os.remove(hands_file(folder))
    except OSError:
        pass


def is_hands_on(tool, inp):
    """Does this tool call of the lead count? Reads never do, pictures included."""
    if SCREEN_TOOL.search(tool):
        return True
    if tool == "Bash":
        cmd = str(inp.get("command") or "")
        return not OWN_FILES.search(cmd)  # the lead's own ledger commands (init, late, ctx) don't count
    if tool in HANDS_TOOLS:
        path = str(inp.get("file_path") or inp.get("notebook_path") or "")
        return not OWN_FILES.search(path)  # the end-of-turn ledger edit doesn't count
    return False


def hands_message(n):
    if n >= HANDS_HARD:
        return (f"HANDS-ON #{n} THIS TURN: stop doing it here. Brief {agent_name('runner')} with what is left now; "
                "every call here is re-sent on every turn (SKILL rule 2).")
    if n == HANDS_SOFT:
        return (f"{n} hands-on calls this turn: finish it here if it is nearly done, otherwise hand the rest to "
                f"{agent_name('runner')} (SKILL rule 2).")
    return ""


def count_hands(data):
    """Count the registered lead's own hands-on call; return the reminder or ''."""
    if data.get("agent_id"):  # a subagent's calls are the work being handed off
        return ""
    tool = str(data.get("tool_name") or "")
    if not is_hands_on(tool, data.get("tool_input") or {}):
        return ""
    hits = find_hits(data, local=True)
    if not hits:
        return ""
    path = hands_file(alert_folder(hits[0]))
    sid = str(data.get("session_id") or "")
    n = 0
    try:
        held = json.loads(read(path))
        if held.get("sid") == sid:
            n = int(held.get("n") or 0)
    except (OSError, ValueError, AttributeError, TypeError):
        pass
    n += 1
    os.makedirs(os.path.dirname(path), exist_ok=True)
    write(path, json.dumps({"sid": sid, "n": n}), 0o600)
    return hands_message(n)


def conn_path():
    return os.path.join(ROOT, ".connectors.json")


def conn_load():
    try:
        d = json.loads(read(conn_path()))
        if isinstance(d, dict):
            d.setdefault("uses", {})
            d.setdefault("known", {})
            if isinstance(d["uses"], dict) and isinstance(d["known"], dict):
                return d
    except (OSError, ValueError):
        pass
    return {"since": NOW, "uses": {}, "known": {}}


def conn_rows(resp):
    """kind "connector" rows of a session_connectors_status response, however it is wrapped."""
    def walk(x, depth=0):
        if depth > 4:
            return []
        if isinstance(x, str):
            try:
                return walk(json.loads(x), depth + 1)
            except ValueError:
                return []
        if isinstance(x, dict):
            if isinstance(x.get("servers"), list):
                return [r for r in x["servers"] if isinstance(r, dict) and r.get("kind") == "connector"]
            for k in ("text", "content", "result", "structuredContent"):
                if k in x:
                    got = walk(x[k], depth + 1)
                    if got:
                        return got
            return []
        if isinstance(x, list):
            out = []
            for i in x:
                out += walk(i, depth + 1)
            return out
        return []
    return walk(resp)


def conn_use(d, key, sid):
    """Record a use now, keeping who else used it within CONN_IDLE (the `connectors` command needs it)."""
    d["uses"][key] = {"t": NOW, "s": sid, "by": dict(conn_by(d["uses"].get(key)), **{sid: NOW})}


def conn_by(use):
    """{session: last use} within CONN_IDLE of one entry; older entries hold only the last session."""
    use = use or {}
    by = use.get("by") if isinstance(use.get("by"), dict) else {str(use.get("s")): use.get("t")} if use.get("s") else {}
    return {s: float(t) for s, t in by.items() if NOW - float(t or 0) <= CONN_IDLE}


def conn_uses(d, key, name):
    """The log entries of one connector: by id, by name, and as the terminal names its tools."""
    cli = "claude_ai_" + re.sub(r"[^A-Za-z0-9_-]", "_", name)
    return [d["uses"][k] for k in dict.fromkeys((key, name, cli)) if isinstance(d["uses"].get(k), dict)]


def conn_find(d, want):
    """The key of a known connector by id or name, any case, or None. Two of one name: the one that is on."""
    hits = [k for k, v in d["known"].items() if want.lower() in (k.lower(), str(v.get("name") or "").lower())]
    return min(hits, key=lambda k: d["known"][k].get("status") == "disabled", default=None)


def conn_switched(entry, status, sid, turn):
    """The status to believe: a switch wins over an answer that still shows the state before it, for
    the rest of the turn it was made in and, in other sessions, for CONN_SETTLE. After that, and
    in the next turn of the session that switched, the answer is a real change."""
    sw = entry.get("switch")
    if not isinstance(sw, dict) or (status != "disabled") == bool(sw.get("on")):
        return status
    if sw.get("s") == sid and sw.get("turn") and turn:
        held = sw["turn"] == turn
    else:
        held = NOW - float(sw.get("t") or 0) < CONN_SETTLE
    if held:
        return "connected" if sw.get("on") else "disabled"
    entry.pop("switch")
    return status


def conn_update(d, data):
    """Apply one tool call to the use log; True when something changed."""
    tool = str(data.get("tool_name") or "")
    sid = str(data.get("session_id") or "")[:8]
    turn = str(data.get("prompt_id") or "")
    changed = False
    if tool == "mcp__ccd_connectors__session_connectors_status":
        rows = conn_rows(data.get("tool_response"))
        if rows:
            old, known = d["known"], {}
            for r in rows:
                key, name = str(r.get("id") or r.get("name") or ""), str(r.get("name") or r.get("id") or "")
                if not key:
                    continue
                was = old.get(key) or old.get(conn_find(d, name)) or {}
                known[key] = {"name": name, "status": conn_switched(was, str(r.get("status") or ""), sid, turn)}
                if was.get("switch"):
                    known[key]["switch"] = was["switch"]
                if known[key]["status"] != "disabled":  # seen on for the first time: idle only 2 h from now
                    on_at = NOW if was.get("status", "disabled") == "disabled" else was.get("on_at")
                    if on_at:
                        known[key]["on_at"] = on_at
            d["known"] = known
            d["known_at"] = NOW
            changed = True
    elif tool == "mcp__ccd_connectors__set_session_connector_enabled":
        inp = data.get("tool_input") or {}
        want = str(inp.get("connector") or inp.get("connector_id") or "").strip()
        if want:
            on = bool(inp.get("enabled"))
            key = conn_find(d, want) or want
            entry = d["known"].setdefault(key, {"name": want})
            entry["status"] = "connected" if on else "disabled"
            entry["switch"] = {"on": on, "t": NOW, "s": sid, "turn": turn}
            if on:  # just turned on: not idle until CONN_IDLE has passed
                entry["on_at"] = NOW
                conn_use(d, key, sid)
            changed = True
    if tool.startswith("mcp__"):
        server = tool.split("__")[1] if tool.count("__") >= 2 else ""
        old = d["uses"].get(server) or {}
        if server and (NOW - float(old.get("t") or 0) >= CONN_THROTTLE or old.get("s") != sid):
            conn_use(d, server, sid)
            changed = True
    return changed


def log_connector_use(data):
    """Only with "Track connectors: yes" in the profile, then for every session: record this
    mcp__ tool use, with no output. Locked, written atomically."""
    tool = str(data.get("tool_name") or "")
    if not tool.startswith("mcp__") or not profile_on("Track connectors"):
        return
    path = conn_path()
    try:  # cheap path: nothing to write when this session logged this server under a minute ago
        server = tool.split("__")[1]
        old = conn_load()["uses"].get(server) or {}
        if (not tool.startswith("mcp__ccd_connectors__") and old.get("s") == str(data.get("session_id") or "")[:8]
                and NOW - float(old.get("t") or 0) < CONN_THROTTLE):
            return
    except Exception:
        pass
    os.makedirs(ROOT, exist_ok=True)
    with Lock(ROOT):  # concurrent sessions: read-change-write under one lock, the write itself atomic
        d = conn_load()
        if conn_update(d, data):
            write(path, json.dumps(d, sort_keys=True), 0o600)


def idle_connectors(d):
    """Names of claude.ai connectors that are on and no session used in CONN_IDLE."""
    since = float(d.get("since") or NOW)
    keep = CONN_CORE | {n.strip().lower() for n in profile_option("Keep connectors on").split(",") if n.strip()}
    out = []
    for key, v in sorted(d.get("known", {}).items(), key=lambda kv: str(kv[1].get("name", "")).lower()):
        name = str(v.get("name") or key)
        if v.get("status") != "connected" or name.lower() in keep:
            continue
        if key.startswith(("ccd_", "plugin:", "plugin_")) or name.startswith(("ccd_", "plugin:")):
            continue
        last = max([since, float(v.get("on_at") or 0)] + [float(u.get("t") or 0) for u in conn_uses(d, key, name)])
        if NOW - last > CONN_IDLE:
            out.append(name)
    return out


def connectors_line(start=True):
    """One line (<= CONN_LINE_CAP bytes) for the lead: what to switch off now, or ''."""
    try:
        if not profile_on("Track connectors") or not os.path.exists(conn_path()):
            return ""
        d = conn_load()
        if not d["known"]:
            return ("Connectors: call session_connectors_status once so the hook learns which are on "
                    "(it then names the ones to switch off: unused for 2 h).") if start else ""
        idle = idle_connectors(d)
        if not idle:
            return ""
        head, tail = CONN_HEAD, ""
        if NOW - float(d.get("known_at") or NOW) > 3 * 86400:
            tail = " (list is old: session_connectors_status first)"
        names = ""
        for i, n in enumerate(idle):
            more = f" +{len(idle) - i} more" if i else ""
            cand = (names + ", " if names else "") + n
            if len((head + cand + tail + f" +{len(idle)} more").encode()) > CONN_LINE_CAP:
                names += more
                break
            names = cand
        return (head + names + tail)[:CONN_LINE_CAP]
    except Exception:
        return ""


def conn_told(folder, sid, mark=False):
    """True when this session got the connector line under CONN_IDLE ago; mark=True records it now."""
    path = os.path.join(folder, ".connectors-told")
    try:
        told = {k: float(t) for k, t in json.loads(read(path)).items() if NOW - float(t) < CONN_IDLE}
    except (OSError, ValueError, TypeError, AttributeError):
        told = {}
    if mark:
        os.makedirs(folder, exist_ok=True)
        write(path, json.dumps(dict(told, **{sid: NOW})), 0o600)
    return sid in told


def print_prompt(out, folder, data):
    """The prompt hook's lines (PROMPT_CAP), then the connector line, at most once per CONN_IDLE per
    session and only when it fits whole. Nothing idle: nothing printed."""
    text = "\n".join(out)[:PROMPT_CAP]
    try:
        sid = str(data.get("session_id") or "")
        line = "" if conn_told(folder, sid) else connectors_line(start=False)
        both = "\n".join(t for t in (text, line) if t)
        if line and len(both.encode()) < PROMPT_BYTES:
            conn_told(folder, sid, mark=True)
            text = both
    except Exception:
        pass
    if text:
        print(text)


def cmd_connectors(args):
    """connectors [name]: may this one go off now, or (no name) when each server was last used."""
    if not profile_on("Track connectors"):
        print("connector use is not tracked (profile line `Track connectors: yes`): switch one off only on a yes.")
        return
    if not os.path.exists(conn_path()):
        print("no connector log yet: call session_connectors_status first.")
        return
    d, want = conn_load(), " ".join(args).strip()
    if want:
        key = conn_find(d, want)
        if not key:
            print(f"{want}: not in the log; call session_connectors_status first.")
            return
        name = str(d["known"][key].get("name") or key)
        if d["known"][key].get("status") == "disabled":
            print(f"{name}: already off.")
            return
        if name.lower() in (CONN_CORE | {n.strip().lower() for n in profile_option("Keep connectors on").split(",") if n.strip()}):
            print(f"{name}: stays on.")
            return
        mine = {i[:8] for i in cli_ids()}
        others = [t for u in conn_uses(d, key, name) for s, t in conn_by(u).items() if s not in mine]
        if others:
            print(f"{name}: another session used it {int((NOW - max(others)) / 60)} min ago. Leave it on; the hook names it later.")
        else:
            print(f"{name}: no other session on this computer used it in 2 h. Switch it off (account-wide, say so).")
        return
    day = lambda t: time.strftime("%Y-%m-%d %H:%M", time.localtime(float(t)))
    print(f"Log since {day(d.get('since') or NOW)}, this computer only. A server not listed: no use since then.")
    names = {}
    for key, v in d["known"].items():
        name = str(v.get("name") or key)
        used = [float(u.get("t") or 0) for u in conn_uses(d, key, name)]
        names.update({k: 1 for k in (key, name, "claude_ai_" + re.sub(r"[^A-Za-z0-9_-]", "_", name))})
        if v.get("status") != "disabled":
            print(f"- {name} (connector, on): " + (f"last used {day(max(used))}" if used else "no use logged"))
    for key, u in sorted(d["uses"].items()):
        if key not in names and not key.startswith("ccd_"):
            print(f"- {key} (plugin or local): last used {day(u.get('t') or 0)}")


# ---------- the "What's running" page ----------

def page_of(text):
    """(link, slug, line) from the ledger's Setup section, or None. That line is the page's only
    source: `- What's running page: <link> · slug: <uuid>`; a placeholder without a slug is no page."""
    m = PAGE_LINE.search(section(text, "Setup"))
    return (m.group(1), m.group(2).lower(), m.group(0).strip()) if m else None


def page_off():
    """True with "What's running page: off" in the profile. Without that line the page is on."""
    return any(re.match(r"(?:no|off|false)\b", profile_option(f"What{q}s running page"), re.I) for q in ("'", "\u2019"))


def page_hits(data):
    """[(state file, link, slug)] of the ledgers this session leads that have a page."""
    out = []
    if page_off():
        return out
    for hit in find_hits(data, local=True):
        try:
            page = page_of(read(hit["path"]))
        except OSError:
            continue
        if page:
            out.append((os.path.join(alert_folder(hit), ".page-guard.json"), page[0], page[1]))
    return out


def page_state(path, sid):
    try:
        held = json.loads(read(path))
        if held.get("sid") == sid and isinstance(held.get("rows"), list):
            return held
    except (OSError, ValueError, AttributeError):
        pass
    return {"sid": sid, "rows": [], "plan": False, "wrote": False, "told": False}


def page_save(path, state):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    write(path, json.dumps(state), 0o600)


def page_rows(rows):
    shown = ", ".join(str(r)[:60] for r in rows[:6])
    return shown + (f" +{len(rows) - 6} more" if len(rows) > 6 else "")


def step_time_note(ops):
    """The warning for the first step whose time is over 5 minutes off, or ''."""
    import datetime
    utc = datetime.timezone.utc
    now = datetime.datetime.fromtimestamp(NOW, utc)
    for op in ops:
        if not str(op.get("path", "")).startswith("steps/"):
            continue
        at = str((op.get("data") or {}).get("at") or "")
        if not at:
            continue
        try:
            # Python 3.9 reads neither "Z" nor the "+0530" that `date +%z` writes
            iso = re.sub(r"([+-]\d\d)(\d\d)$", r"\1:\2", at.replace("Z", "+00:00"))
            off = abs((datetime.datetime.fromisoformat(iso) - now).total_seconds())
        except (ValueError, TypeError):
            off = 9e9
        if off > PAGE_STEP_OFF:
            local = now.astimezone().replace(microsecond=0).isoformat()  # this computer's zone, with its own offset
            return ("What's running page: the step time 'at' you wrote is wrong (guessed). The real time is " + local
                    + ". Correct a step you just finished or started now, and run `date` before each step.")
    return ""


def page_note(data):
    """After a tool call: the reminder or warning about this ledger's page, or ''."""
    tool = str(data.get("tool_name") or "")
    helper = bool(data.get("agent_id"))  # subagents share the lead's session_id; only they carry an agent_id
    if tool in PAGE_STARTS:
        pages = [] if helper else page_hits(data)
        if not pages:
            return ""
        path, _, slug = pages[0]
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with Lock(os.path.dirname(path)):
            s = page_state(path, str(data.get("session_id") or ""))
            if s.get("told") and not s.get("wrote"):
                return ""  # told once and never wrote: this session may have no artifact tools, so don't nag
            if not s.get("told"):
                page_save(path, dict(s, told=True))
        return (f"What's running page: add or update this job's row now (db_write {slug} sessions/<id>, kind helper or "
                "session, state, doing, expect) and its plan/* item, in this turn. Its brief must tell it to add one step per "
                "main action: steps/<job>_<nn> {job: row id, text, status done|working|failed, at ISO with offset}; on its report, "
                "write the steps it skipped. No db_write tool in this session: skip all of this.")
    if not PAGE_WRITE.match(tool):
        return ""
    inp = data.get("tool_input") or {}
    to = str(inp.get("slug") or "").strip().rstrip("/")
    page = next((p for p in page_hits(data) if to and (to.lower() == p[2] or to == p[1].rstrip("/"))), None)
    if not page:
        return ""
    ops = inp.get("ops") or []
    if isinstance(ops, str):
        try:
            ops = json.loads(ops)
        except ValueError:
            ops = []
    ops = [o for o in ops if isinstance(o, dict)] if isinstance(ops, list) else []
    note = step_time_note(ops)
    if helper:
        return note
    paths = [str(o.get("path", "")) for o in ops]
    touched = [p.split("/", 1)[1] for p in paths if p.startswith("sessions/")]
    os.makedirs(os.path.dirname(page[0]), exist_ok=True)
    with Lock(os.path.dirname(page[0])):  # writes sent together must not lose each other's rows
        s = page_state(page[0], str(data.get("session_id") or ""))
        s["rows"] = sorted(set(s["rows"]) | set(touched))
        s["plan"] = bool(s.get("plan")) or any(p.startswith("plan/") for p in paths)
        page_save(page[0], dict(s, wrote=True))
    if note or not touched or s["plan"]:
        return note
    return (f"What's running page: you changed session rows {page_rows(s['rows'])} but no plan item yet this turn. Update every "
            f"plan/* item tied to that work now (db_list {page[2]} plan; status working/waiting/done/todo + a true 'now' line; "
            "add an item for new work). Row and plan item always change together.")


def may_remind(data):
    """Can this tool call earn a reminder at all? Looks at the call only, so the rest costs nothing."""
    tool = str(data.get("tool_name") or "")
    if PAGE_WRITE.match(tool):
        return True  # a helper's step times are checked too
    return not data.get("agent_id") and (tool in PAGE_STARTS or is_hands_on(tool, data.get("tool_input") or {}))


def cmd_posttool():
    data = hook_input()
    try:
        log_connector_use(data)
    except Exception:
        pass
    if not may_remind(data) or not find_hits(data, local=True) or not first_call("posttool", data):
        return  # a second copy of the hooks neither counts this call again nor repeats the reminder
    notes = [count_hands(data)[:300]]
    try:
        notes.append(page_note(data)[:PAGE_NOTE_CAP])
    except Exception:
        pass
    msg = "\n".join(n for n in notes if n)
    if msg:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": msg}}))


def cmd_stop():
    """Hold the end of a turn once when a row of the page changed and no plan item did.
    No ledger, no page line, or nothing changed: silent. Nothing else may hold a reply."""
    data = hook_input()
    if data.get("agent_id"):
        return
    sid = str(data.get("session_id") or "")
    for path, _, slug in page_hits(data):
        if not os.path.exists(path):
            continue
        with Lock(os.path.dirname(path)):  # read and reset as one step, so a doubled hook blocks once
            s = page_state(path, sid)
            page_save(path, dict(s, rows=[], plan=False))
        if s["rows"] and not s.get("plan") and not data.get("stop_hook_active"):
            print(json.dumps({"decision": "block", "reason": (
                f"What's running page out of step: session rows {page_rows(s['rows'])} changed this turn but no plan item did. "
                f"The user reads the plan to know what's happening: db_list {slug} plan, fix every item tied to this work "
                "(status + now line), then finish.")[:PAGE_NOTE_CAP]}))
            return


def cmd_subagent():
    data = hook_input()
    if not find_hits(data, local=True) and not (os.environ.get("CLAUDE_CODE_CHILD_SESSION") == "1"
                                                and profile_on("Helper rules in all app sessions")):
        return
    if not first_call("subagent", data):
        return
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "SubagentStart",
                                             "additionalContext": HELPER_RULES + ANSWER_USER + profile_helpers()}}))


# ---------- commands the lead runs ----------

def unregister(path, ids):
    folder = os.path.dirname(path)
    write_sidecar(folder, [i for i in sidecar(folder) if i not in ids])
    text = read(path)
    idx, reg = reg_line(text)
    lines = text.split("\n")
    line = "<!-- orchestrator-sessions: " + " ".join(r for r in reg if r not in ids) + " -->"
    if idx is None:
        lines.insert(0, line)
    else:
        lines[idx] = line
    write(path, "\n".join(lines))


def cmd_init(args):
    move = "--move" in args
    args = [a for a in args if a != "--move"]
    if not args:
        sys.exit("usage: ledger-hook.py init <slug> [title] [--move]")
    slug = re.sub(r"[^a-z0-9-]+", "-", args[0].lower()).strip("-")
    if not slug:
        sys.exit("error: the slug is empty. Use letters, digits and dashes, e.g. shop-checkout.")
    ids = cli_ids()
    host = os.environ.get("CLAUDE_CODE_HOST_SESSION_ID", "").strip()
    folder = os.path.join(ROOT, slug)
    path = os.path.join(folder, "ledger.md")
    elsewhere = [p for p in matches(ids) if os.path.abspath(p) != os.path.abspath(path)]
    if elsewhere and not move:
        names = ", ".join(os.path.basename(os.path.dirname(p)) for p in elsewhere)
        sys.exit(f"error: this session already runs the orchestrator '{names}'. One session, one ledger. "
                 f"To switch it to '{slug}', run init again with --move.")
    for other in elsewhere:
        unregister(other, ids)
        print(f"moved this session out of {other}")
    exists = os.path.exists(path)
    title = " ".join(args[1:])
    if not title and exists:
        title = next((l[2:].strip() for l in read(path).splitlines() if l.startswith("# ")), "")
    title = title or slug
    link = f"[{title} (from {TODAY})](#{host})" if host else f"{title} (from {TODAY}, no app link)"
    os.makedirs(folder, exist_ok=True)
    if not exists:
        tpl = read(os.path.join(SKILL, "templates", "ledger.md"))
        for k, v in {"{{TITLE}}": title, "{{DATE}}": TODAY, "{{SESSION}}": " ".join(ids),
                     "{{ORCH_LINK}}": link, "{{HOST}}": host, "{{CWD}}": os.getcwd()}.items():
            tpl = tpl.replace(k, v)
        write(path, tpl)
        if ids:
            write_sidecar(folder, ids)
        write(os.path.join(folder, "notes.md"),
              f"# {title}: notes\n\nPaths, how-tos and setup detail for this orchestrator, read only when needed. "
              "The ledger links this file in one line.\n")
        write(os.path.join(folder, "archive.md"),
              f"# {title}: ledger archive\n\nFinished or superseded items moved out of ledger.md. Newest at the bottom.\n")
        write_sources(folder, title)
        print(f"created {path}\n{helpers_line()}")
        if profile_block():
            print(profile_block())
        return
    notes = os.path.join(folder, "notes.md")
    if not os.path.exists(notes):  # older ledgers have none
        write(notes, f"# {title}: notes\n\nPaths, how-tos and setup detail for this orchestrator, read only "
                     "when needed. The ledger links this file in one line.\n")
    if not os.path.exists(os.path.join(folder, "sources.md")):  # older ledgers have none
        write_sources(folder, title)
    refresh_rules_line(path)
    text = read(path)
    new_msgs = unsaved(path)  # before registering: registering is not a save
    idx, line_reg = reg_line(text)
    side = sidecar(folder)
    reg = line_reg + [i for i in side if i not in line_reg]
    new = [i for i in ids if i not in reg]
    if not ids:
        print(f"exists, nothing registered (this shell has no session id): {path}")
    elif not new and idx is not None and not set(reg) - set(line_reg):
        print(f"already registered: {path}")
        if set(reg) - set(side):
            write_sidecar(folder, reg)
    else:
        lines = text.split("\n")
        body = "\n".join(lines[:idx] + lines[idx + 1:]) if idx is not None else text
        if new and not any(i in reg for i in ids):  # a new session for this ledger, not a new id of a known one
            body = body.replace("- Orchestrator sessions: ", f"- Orchestrator sessions: {link}, ", 1)
        allids = reg + new
        keep_mtime(path, lambda: write(path, "<!-- orchestrator-sessions: " + " ".join(allids) + " -->\n" + body))
        write_sidecar(folder, allids)
        print(f"registered this session in {path}" if new else f"restored the registration line in {path}")
    if ids:
        hits = scan(lambda r: any(i in r for i in ids))
        others = [h["path"] for h in hits if os.path.abspath(h["path"]) != os.path.abspath(path)]
        if others:
            print("WARNING: this session is also registered in " + ", ".join(short(o) for o in others)
                  + ". Fix: ledger-hook.py init <slug> --move")
        print(ledger_output(path, read(path), None, new_msgs))


def write_sources(folder, title):
    tpl = os.path.join(SKILL, "templates", "sources.md")
    try:
        body = read(tpl).replace("{{TITLE}}", title)
    except OSError:
        body = f"# {title}: sources\n"
    write(os.path.join(folder, "sources.md"), body)


def refresh_rules_line(path):
    """Ledgers made by older versions carry an old Rules line; take it from the template."""
    try:
        tpl = next((l for l in read(os.path.join(SKILL, "templates", "ledger.md")).splitlines()
                    if l.startswith("Orchestrator ledger.")), None)
        text = read(path)
        lines = text.split("\n")
        for i, l in enumerate(lines[:8]):
            if l.startswith("Orchestrator ledger.") and tpl and l != tpl:
                lines[i] = tpl
                keep_mtime(path, lambda: write(path, "\n".join(lines)))
                break
    except OSError:
        pass


def cmd_find(args):
    words = [w.lower() for w in args if len(w) > 1]
    if not words:
        sys.exit("usage: ledger-hook.py find <words...>")
    hits = 0
    for folder in folders():
        path = os.path.join(folder, "ledger.md")
        try:
            text = read(path)
        except OSError:
            continue
        title = next((l[2:] for l in text.splitlines() if l.startswith("# ")), path)
        hay = (title + section(text, "Goal") + section(text, "Asks")).lower()
        if any(w in hay for w in words):
            hits += 1
            status = re.search(r"Status:\s*([^·\n]+)", text)
            orch = re.search(r"Orchestrator sessions:\s*(.+)", text)
            print(f"{os.path.basename(folder)} | {title} | "
                  f"{status.group(1).strip() if status else '?'} | {orch.group(1).strip() if orch else '?'}")
    if not hits:
        print("no orchestrator ledger matches")


def cmd_inbox(args):
    n = int(args[0]) if args and args[0].isdigit() else 15
    paths = matches(cli_ids())
    if not paths:
        sys.exit("this session is not a registered orchestrator")
    lines = inbox_lines(os.path.dirname(paths[0]))
    if lines:
        print("\n".join(lines[-n:]))
    else:
        started = re.search(r"Started:\s*(\d{4}-\d{2}-\d{2})", read(paths[0]))
        print(NO_INBOX if started and started.group(1) < TODAY else NO_INBOX_NEW)


def cmd_late(args):
    """What the lead's one-shot wake-up timer runs (expect + 10 min): the OVERDUE
    lines of this session's ledger (or of <slug>), or "on time". --after <min> sleeps first
    (at most 12 h), so the timer is one allowed command run in the background."""
    args = list(args)
    if "--after" in args:
        i = args.index("--after")
        mins = float(args[i + 1]) if i + 1 < len(args) else 0
        del args[i:i + 2]
        time.sleep(max(0.0, min(mins, 720.0)) * 60)
        global NOW
        NOW = float(os.environ.get("ORCH_TEST_NOW") or time.time())
    if args:
        paths = [os.path.join(ROOT, args[0], "ledger.md")]
        if not os.path.exists(paths[0]):
            sys.exit(f"no ledger {args[0]}")
    else:
        paths = matches(cli_ids())
        if not paths:
            sys.exit("this session is not a registered orchestrator")
    late = overdue(read(paths[0]))
    print("\n".join(overdue_line(t, l) for t, l in late) if late else "on time: no working helper is late")


def cmd_filed():
    """No-op: nothing needs marking; the ledger is updated at the end of a turn."""
    print("not needed: add asks to the ledger in your end-of-turn edit")


HOOKS = {"start": cmd_start, "prompt": cmd_prompt, "precompact": cmd_precompact,
         "stop": cmd_stop, "subagent": cmd_subagent, "pretool": cmd_pretool,
         "posttool": cmd_posttool}
COMMANDS = {"init": cmd_init, "find": cmd_find, "inbox": cmd_inbox, "late": cmd_late, "connectors": cmd_connectors, "filed": lambda args: cmd_filed()}


def main():
    cmd, args = (sys.argv[1], sys.argv[2:]) if len(sys.argv) > 1 else ("", [])
    if cmd in HOOKS:
        # A hook must never break a session: its output is held back until it has finished,
        # and any error (even exit 2, which would block or erase a prompt) becomes exit 0, no output.
        import io
        real, buf = sys.stdout, io.StringIO()
        sys.stdout = buf
        try:
            HOOKS[cmd]()
            if os.environ.get("ORCH_TEST_FAIL") == cmd:
                raise RuntimeError("test failure")
            sys.stdout = real
            real.write(buf.getvalue())
            real.flush()
        except BaseException:
            sys.stdout = real
            if CLAIM.get("mark"):  # let a doubled call print instead
                try:
                    os.remove(CLAIM["mark"])
                except OSError:
                    pass
            os._exit(0)
        if CLAIM.get("mark"):
            try:
                with open(CLAIM["mark"], "w") as fh:
                    fh.write("done")
            except OSError:
                pass
        return
    if cmd not in COMMANDS:
        return  # an unknown or retired subcommand: exit 0, print nothing
    try:
        COMMANDS[cmd](args)
    except SystemExit:
        raise
    except Exception as exc:
        sys.exit(f"error: {exc}")


if __name__ == "__main__":
    main()
