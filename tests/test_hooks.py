"""End-to-end tests for the hooks, ctx.py and watchdog.py, in a throwaway HOME.

Run: python3 tests/test_hooks.py   (optional argument: another plugin folder)
The watchdog's picture and notification paths need macOS; everything else also runs on Linux.
"""
import json
import re
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import time

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLUGIN = sys.argv[1] if len(sys.argv) > 1 else os.path.join(REPO, "plugin")
SKILL = os.path.join(PLUGIN, "skills", "orchestrator")
NAME = json.load(open(os.path.join(PLUGIN, ".claude-plugin", "plugin.json")))["name"]
HOOKS_JSON = os.path.join(PLUGIN, "hooks", "hooks.json")
HOOK = os.path.join(SKILL, "scripts", "ledger-hook.py")
CTX = os.path.join(SKILL, "scripts", "ctx.py")
home = tempfile.mkdtemp(prefix="orch-test-")
ROOT = os.path.join(home, ".claude", "orchestrators")
SID_A, HOST_A = "aaaaaaaa-1111-2222", "app_aaaaaaaa-0000"
SID_B, HOST_B = "bbbbbbbb-1111-2222", "app_bbbbbbbb-0000"
results = []


def run(script, args, sid=None, host=None, stdin=None, extra=None):
    env = {"HOME": home, "PATH": os.environ["PATH"], "ORCH_NO_DEDUPE": "1", "TMPDIR": home}
    if os.environ.get("TZ"):  # so the whole suite can run in another zone: TZ=Asia/Kolkata python3 tests/test_hooks.py
        env["TZ"] = os.environ["TZ"]
    if sid:
        env["CLAUDE_CODE_SESSION_ID"] = sid
    if host:
        env["CLAUDE_CODE_HOST_SESSION_ID"] = host
    env.update(extra or {})
    p = subprocess.run([sys.executable, "-I", script] + args, input=stdin or "",
                       capture_output=True, text=True, env=env, cwd=home)
    return p.returncode, p.stdout, p.stderr


def profile(text):
    """Write the user's profile, or remove it with None."""
    path = os.path.join(ROOT, "profile.md")
    if text is None:
        if os.path.exists(path):
            os.remove(path)
        return
    os.makedirs(ROOT, exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def hook(cmd, payload, sid=None, host=None):
    return run(HOOK, [cmd], sid=sid, host=host, stdin=json.dumps(payload))


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(("PASS  " if ok else "FAIL  ") + name + (("  |  " + str(detail)[:300]) if detail and not ok else ""))


def ledger(slug):
    return os.path.join(ROOT, slug, "ledger.md")


def plain(out):
    """A prompt hook's output without the updated-rules line, which a hand-registered session gets once (69)."""
    return "\n".join(l for l in out.split("\n") if not l.startswith("RULES UPDATED"))


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


# 1 init creates the ledger with both ids and an app link
rc, out, err = run(HOOK, ["init", "Shop Labels!!", "Jar", "labels"], SID_A, HOST_A)
text = read(ledger("shop-labels")) if os.path.exists(ledger("shop-labels")) else ""
first = text.split("\n", 1)[0]
check("1 init: slug cleaned, both ids on line 1", rc == 0 and SID_A in first and HOST_A in first, out + err)
check("1 init: app link written, archive created",
      f"[Jar labels (from " in text and f"](#{HOST_A})" in text
      and os.path.exists(os.path.join(ROOT, "shop-labels", "archive.md")), text[:400])
check("1 init: no unfilled placeholders", "{{" not in text, text[:400])
check("1 init: notes.md made and linked in one line", os.path.exists(os.path.join(ROOT, "shop-labels", "notes.md"))
      and text.count("notes.md next to this file") == 1, text[:600])

# 2 empty slugs are refused and write nothing
for bad in ("", "!!!"):
    rc, out, err = run(HOOK, ["init", bad, "x"], SID_A, HOST_A)
    check(f"2 init {bad!r}: refused", rc != 0 and "slug is empty" in err, out + err)
check("2 nothing written outside a slug folder", not os.path.exists(os.path.join(ROOT, "ledger.md")))
rc, out, err = run(HOOK, ["init"], SID_A, HOST_A)
check("2 init with no arguments: usage error", rc != 0 and "usage" in err, out + err)
rc, out, err = run(HOOK, ["init", "../../evil", "x"], SID_B, HOST_B)
check("2 path stays inside the root", os.path.exists(ledger("evil")) and not os.path.exists(os.path.join(home, "evil")), out + err)
shutil.rmtree(os.path.join(ROOT, "evil"))

# 3 start: by session id, by app id only, and not for strangers
rc, out, err = hook("start", {"session_id": SID_A, "source": "startup"}, host=HOST_A)
check("3 start prints the ledger", out.startswith("ORCHESTRATOR LEDGER (~/.claude/orchestrators/shop-labels/ledger.md)") and "# Jar labels" in out, out[:200])
proj0 = os.path.join(home, ".claude", "projects", "-proj-0")
os.makedirs(proj0)
for _sid in (SID_A, "cccccccc-new-id-after-clear", "eeeeeeee-new-after-clear"):
    open(os.path.join(proj0, _sid + ".jsonl"), "w").write("{}\n")
rc, out, err = hook("start", {"session_id": "cccccccc-new-id-after-clear", "source": "clear", "transcript_path": os.path.join(proj0, "cccccccc-new-id-after-clear.jsonl")}, host=HOST_A)
check("3 start after /clear: found by the app id", "# Jar labels" in out, out[:200])
rc, out, err = hook("start", {"session_id": "dddddddd-stranger", "source": "startup"}, host="app_dddddddd-9999")
check("3 start for an unregistered session: no output", out == "" and rc == 0, out[:200])
rc, out, err = hook("start", {"session_id": "aaaaaaaa", "source": "startup"})
check("3 a prefix of an id does not match", out == "", out[:200])

# 4 prompt: saves the message, prints one short line, stays under 400 characters
long_msg = "Fix the sold-out badge on the cart page. " * 60
rc, out, err = hook("prompt", {"session_id": SID_A, "prompt": long_msg}, host=HOST_A)
inbox = os.path.join(ROOT, "shop-labels", "inbox.md")
itext = read(inbox) if os.path.exists(inbox) else ""
check("4 prompt saves the message", "Fix the sold-out badge" in itext, itext[:300])
saved = [l for l in itext.splitlines() if l.startswith("- 20")]
check("4 saved line keeps 2,000 characters, then is cut", len(saved) == 1 and 2000 < len(saved[0]) < 2052 and saved[0].endswith(" …"), len(saved[0]) if saved else "none")
check("4 inbox file is private (600)", os.path.exists(inbox) and stat.S_IMODE(os.stat(inbox).st_mode) == 0o600)
check("4 prompt output: no end-of-turn nag, at most 400 characters", "end of this turn" not in out and "Add new asks" not in out and len(out) <= 400, out)
check("4 prompt output demands no work before the reply", not any(w in out.lower() for w in ("before other work", "before any other work", "file them", "save the ledger")), out)
rc, out, err = hook("prompt", {"session_id": "dddddddd-stranger", "prompt": "hello"}, host="app_dddddddd-9999")
check("4 unregistered session: no output, no file", out == "" and len(os.listdir(ROOT)) == 1, os.listdir(ROOT))

# 5 asks: every bullet style, long titles, the 'more' line survives
L = ledger("shop-labels")
base = read(L)
asks = ['- **Sold-out badge (11 Dec):** "make it loud" · building · cart session',
        '* star bullet ask', '1. numbered ask', '+ plus ask']
write = lambda t: open(L, "w", encoding="utf-8").write(t)
write(base.replace("## Asks\n", "## Asks\n" + "\n".join(asks) + "\n", 1))
rc, out, err = hook("prompt", {"session_id": SID_A, "prompt": "second message"}, host=HOST_A)
check("5 all four bullet styles are read", "OPEN ASKS (4)" in out and "Sold-out badge (11 Dec)" in out
      and "star bullet ask" in out and "numbered ask" in out and "plus ask" in out and len(out) <= 400, out)
many = [f"- **Ask number {n} " + "with a very long title " * 8 + f"(11 Dec):** words" for n in range(1, 13)]
write(base.replace("## Asks\n", "## Asks\n" + "\n".join(many) + "\n", 1))
rc, out, err = hook("prompt", {"session_id": SID_A, "prompt": "third message"}, host=HOST_A)
lines = out.rstrip("\n").splitlines()
check("5 12 long asks: output fits 400 characters", len(out) <= 400, len(out))
check("5 12 long asks: count shown, list cut",
      lines[0].startswith("OPEN ASKS (12)") and lines[0].endswith("…"), lines)
write(base)

# 6 unsaved messages show on start until the ledger is saved again
now = time.time()
os.utime(L, (now - 3600, now - 3600))
rc, out, err = hook("start", {"session_id": SID_A, "source": "compact"}, host=HOST_A)
check("6 start lists messages newer than the ledger", "MESSAGES FROM THE USER SINCE THE LEDGER WAS LAST SAVED: 3" in out and "third message" in out, out[:600])
check("6 compaction notice is printed above the ledger", "JUST COMPACTED" in out and out.index("JUST COMPACTED") < out.index("# Jar labels"), out[:300])
note = out[out.index("JUST COMPACTED"):out.index("# Jar labels")]
check("6 compaction notice says keep going in this session", "Keep going in this session" in note and "continue from Next" in note, note)
check("6 compaction notice gives no hand-over advice", not any(w in note.lower() for w in ("fresh orchestrator", "fresh session", "write the hand-over", "compact twice", "start a fresh")), note)
rc, out2, err = hook("prompt", {"session_id": SID_A, "prompt": "fourth message"}, host=HOST_A)
check("6 prompt does not nag about unsaved messages", "message(s) from the user" not in out2 and len(out2) <= 400, out2)
for auto in ("<task-notification>\n<task-id>x</task-id>\n</task-notification>",
             "[SYSTEM NOTIFICATION - NOT USER INPUT]\nThis is an automated background-task event",
             '<cross-session-message from="app_x">hello</cross-session-message>',
             "<side-sessions-event>a session finished</side-sessions-event>",
             'Another Claude session sent a message:\n<cross-session-message from="app_x">hi</cross-session-message>'):
    before = read(inbox)
    rc, out3, err = hook("prompt", {"session_id": SID_A, "prompt": auto}, host=HOST_A)
    check(f"6 automated event is not saved as a user message: {auto[:22]!r}", read(inbox) == before and "end of this turn" not in out3, out3)
rc, out3, err = hook("prompt", {"session_id": SID_A, "prompt": "<pasted_content id=\"1\">my pasted text</pasted_content>"}, host=HOST_A)
check("6 a pasted-only message is saved", "my pasted text" in read(inbox), out3)
os.utime(L, (now + 60, now + 60))
rc, out, err = hook("start", {"session_id": SID_A, "source": "resume"}, host=HOST_A)
check("6 after a ledger save nothing is listed", "MESSAGES FROM THE USER" not in out and "JUST COMPACTED" not in out, out[:300])
os.utime(L, (now, now))

# 7 one session, one ledger
rc, out, err = run(HOOK, ["init", "mail-emails", "Mail", "Shop", "emails"], SID_A, HOST_A)
check("7 second init from the same session is refused", rc != 0 and "already runs the orchestrator 'shop-labels'" in err
      and not os.path.exists(ledger("mail-emails")), out + err)
rc, out, err = run(HOOK, ["init", "mail-emails", "Mail", "Shop", "emails", "--move"], SID_A, HOST_A)
old_first = read(ledger("shop-labels")).split("\n", 1)[0]
check("7 --move switches the session", rc == 0 and os.path.exists(ledger("mail-emails")) and SID_A not in old_first and HOST_A not in old_first, out + err + old_first)
rc, out, err = hook("start", {"session_id": SID_A, "source": "startup"}, host=HOST_A)
check("7 start now prints the new ledger only", "# Mail Shop emails" in out and "WARNING" not in out, out[:200])

# 8 hand-over: a second session registers in the same ledger
rc, out, err = run(HOOK, ["init", "mail-emails"], SID_B, HOST_B)
t = read(ledger("mail-emails"))
first = t.split("\n", 1)[0]
check("8 second session registered", rc == 0 and all(i in first for i in (SID_A, HOST_A, SID_B, HOST_B)), first)
check("8 its link is added once, with the ledger's title", t.count(f"](#{HOST_B})") == 1 and "[Mail Shop emails (from" in t, t[:500])
rc, out, err = run(HOOK, ["init", "mail-emails"], SID_B, HOST_B)
check("8 running init again changes nothing", "already registered" in out and read(ledger("mail-emails")) == t, out)
rc, out, err = run(HOOK, ["init", "mail-emails"], "eeeeeeee-new-id-after-clear", HOST_B)
t2 = read(ledger("mail-emails"))
check("8 a new id of a known session adds no second link", t2.count(f"](#{HOST_B})") == 1 and "eeeeeeee-new-id-after-clear" in t2.split("\n", 1)[0], t2[:300])

# 9 odd registration lines
os.makedirs(os.path.join(ROOT, "odd"))
open(ledger("odd"), "w").write("<!--orchestrator-sessions:ffffffff-1111,gggggggg-2222-->\n# Odd\n\n## Asks\n- one\n")
for sid in ("ffffffff-1111", "gggggggg-2222"):
    rc, out, err = hook("start", {"session_id": sid, "source": "startup"})
    check(f"9 no spaces and commas: {sid[:8]} found", "# Odd" in out, out[:120])
open(ledger("odd"), "w").write("<!-- orchestrator-sessions: ffffffff-1111 -->\r\n# Odd\r\n\r\n## Asks\r\n- one\r\n")
rc, out, err = hook("prompt", {"session_id": "ffffffff-1111", "prompt": "crlf"})
check("9 CRLF ledger still read", "OPEN ASKS (1): one" in out, out)
open(ledger("odd"), "wb").write(b"<!-- orchestrator-sessions: ffffffff-1111 -->\n# Odd \xff\xfe\n\n## Asks\n- one\n")
rc, out, err = hook("start", {"session_id": "ffffffff-1111", "source": "startup"})
check("9 invalid UTF-8 does not break the hook", rc == 0 and "# Odd" in out, out[:120] + err)
shutil.rmtree(os.path.join(ROOT, "odd"))

# 10 a session registered in two ledgers gets a warning and the newest
labels = read(ledger("shop-labels")).replace(" -->", f" {SID_A} -->", 1)
open(ledger("shop-labels"), "w").write(labels)
os.utime(ledger("shop-labels"), (now - 500, now - 500))
rc, out, err = hook("start", {"session_id": SID_A, "source": "startup"}, host=HOST_A)
check("10 two ledgers: warning with both paths, neither ledger printed", "registered in more than one orchestrator ledger" in out
      and ledger("shop-labels") in out and ledger("mail-emails") in out and "# Mail Shop" not in out and "# Jar" not in out, out[:400])
rc, out, err = hook("prompt", {"session_id": SID_A, "prompt": "saved in both"}, host=HOST_A)
check("10 two ledgers: the message is saved in both inboxes", all("saved in both" in read(os.path.join(ROOT, s, "inbox.md")) for s in ("mail-emails", "shop-labels")), out)
rc, out, err = run(HOOK, ["init", "mail-emails", "--move"], SID_A, HOST_A)
check("10 init --move repairs it", SID_A not in read(ledger("shop-labels")).split("\n", 1)[0] and "# Jar labels" in read(ledger("shop-labels")), out + err)

# 11 size caps
big = read(ledger("mail-emails")) + "\n## Backlog\n" + ("- 11 Dec: a backlog line that is fairly long, to fill the file up.\n" * 400)
open(ledger("mail-emails"), "w").write(big)
for n in range(6):
    hook("prompt", {"session_id": SID_A, "prompt": f"late message {n} " + "x" * 400}, host=HOST_A)
os.utime(ledger("mail-emails"), (now - 3600, now - 3600))
rc, out, err = hook("start", {"session_id": SID_A, "source": "compact"}, host=HOST_A)
check("11 start output stays under 10,000 characters", len(out) < 10000, len(out))
check("11 Read line, compaction notice and messages all present, no prune order",
      "the rest (" in out and "JUST COMPACTED" in out and "late message 5" in out and re.search(r"\(\+\d+ older in inbox.md\)", out)
      and "prune" not in out and "cut at" not in out, out[:700])

# 11b ledger limit is 30 KB: big ledgers print the acting sections first, whole lines only
def sized(target, fill_from="Decisions"):
    head = ("<!-- orchestrator-sessions: " + SID_A + " " + HOST_A + " -->\n# Size test\n\nOrchestrator ledger. Rules: x.\n\n"
            "## Setup\n- Status: active · Started: 2026-12-01 · Pruned: 2099-01-01\n- Project folder: /x\n\n## Goal\nShip it.\n\n"
            "## Asks\n" + "".join(f"- **Ask {i} (12 Dec):** \"do thing {i}\" · [working] " + "a" * 120 + "\n" for i in range(12))
            + "ASKS-END\n\n## Now\n- now line one\n- now line two NOW-END\n\n## Next\n- next step NEXT-END\n\n"
            "## Needs you\n- decide colour · NEEDS-END\n\n## Sessions\n- [cart](#app_x) · Opus/high · working SESS-END\n\n## Decisions\n")
    body = head
    i = 0
    while len(body.encode()) < target:
        body += f"- 1{i % 9} Dec: decision {i} " + "d" * 200 + "\n"
        i += 1
    return body
G11 = ledger("mail-emails")
ib11 = os.path.join(ROOT, "mail-emails", "inbox.md")
if os.path.exists(ib11):
    os.remove(ib11)
for kb, name in ((30, "30 KB"), (31, "31 KB")):
    open(G11, "w").write(sized(kb * 1024 - 200 if kb == 30 else kb * 1024))
    rc, out, err = hook("start", {"session_id": SID_A, "source": "startup"}, host=HOST_A)
    lines = out.splitlines()
    read_line = [l for l in lines if l.startswith("Ledger is ") and "the rest (" in l]
    check(f"11b {name}: start output under 9,500 characters", len(out) < 9500, len(out))
    check(f"11b {name}: Asks, Now, Next whole, then Needs you and Sessions",
          all(m in out for m in ("ASKS-END", "NOW-END", "NEXT-END", "NEEDS-END", "SESS-END", "# Size test", "orchestrator-sessions:"))
          and out.index("ASKS-END") < out.index("NOW-END") < out.index("NEXT-END"), out[:400])
    check(f"11b {name}: one Read line names the rest and the absolute path",
          len(read_line) == 1 and "Setup" in read_line[0] and "Decisions" in read_line[0] and G11 in read_line[0]
          and "Read it before acting" in read_line[0], read_line or out[-400:])
    check(f"11b {name}: never cut mid-line", all(l.endswith("d" * 200) for l in lines if l.startswith("- 1") and "decision" in l), "")
    over = [l for l in lines if "over the 30 KB limit" in l]
    check(f"11b {name}: over-limit notice only over 30 KB", (len(over) == 1) == (kb == 31) and "prune" not in out, over)
    if kb == 31:
        open(G11, "w").write(sized(kb * 1024).replace("## Decisions\n", "## Backlog\n"))  # Decisions would be trimmed
        rc, out, err = hook("prompt", {"session_id": SID_A, "prompt": "hello"}, host=HOST_A)
        own = "\n".join(l for l in out.splitlines() if not l.startswith("ONE BUILDER"))  # 12 asks on one builder: a line outside the 300
        check("11b 31 KB: prompt hook says so, within 300 characters", "Over 30 KB" in own and len(own) <= 301, out)
open(G11, "w").write(sized(8 * 1024))
rc, out, err = hook("start", {"session_id": SID_A, "source": "startup"}, host=HOST_A)
check("11b 8 KB: printed whole, no prune or cut message, no Read line",
      read(G11) in out and "prune" not in out and "cut at" not in out and "the rest (" not in out and "over the 30 KB" not in out, out[-300:])
rc, out, err = hook("prompt", {"session_id": SID_A, "prompt": "hello again"}, host=HOST_A)
check("11b 8 KB: prompt hook has no prune or size note", "prune" not in out.lower() and "30 KB" not in out, out)

# 11c one page: over 4 KB one short line at start, never a stop; [done] asks move to archive.md
open(G11, "w").write(sized(6 * 1024))
rc, out, err = hook("start", {"session_id": SID_A, "source": "startup"}, host=HOST_A)
note = [l for l in out.splitlines() if "aim: about 4 KB" in l]
check("11c 6 KB: one short 'aim 4 KB' line, ledger whole", len(note) == 1 and len(note[0]) < 140 and read(G11) in out, note or out[:300])
open(G11, "w").write(sized(3 * 1024))
rc, out, err = hook("start", {"session_id": SID_A, "source": "startup"}, host=HOST_A)
check("11c 3 KB: no size line", "aim: about 4 KB" not in out and "30 KB" not in out, out[:300])
done_ledger = ("<!-- orchestrator-sessions: " + SID_A + " " + HOST_A + " -->\n# Done test\n\n## Setup\n- Status: active · Pruned: 2099-01-01\n\n"
               "## Asks\n- **Blue badge (12 Dec):** [done] shipped in PR 12\n- **Cart fix (13 Dec):** [working] runner on it\n"
               "- **Old logo (11 Dec):** [DONE] seen\n\n## Now\n- [done] is only moved from Asks\n\n## Decisions\n- 12 Dec: blue [done]\n")
open(G11, "w").write(done_ledger)
os.utime(G11, (now - 3600, now - 3600))
A11 = os.path.join(ROOT, "mail-emails", "archive.md")
arch_before = read(A11) if os.path.exists(A11) else ""
rc, out, err = hook("prompt", {"session_id": SID_A, "prompt": "how is the cart?"}, host=HOST_A)
after, arch = read(G11), read(A11)
check("11c prompt moves [done] asks to archive.md with their titles",
      "Blue badge" not in after and "Old logo" not in after and "Cart fix" in after
      and arch.startswith(arch_before) and "done asks (moved by the hook)" in arch
      and "**Blue badge (12 Dec):** [done] shipped in PR 12" in arch and "Old logo" in arch, (after, arch[-300:]))
check("11c [done] outside Asks stays put", "- [done] is only moved from Asks" in after and "- 12 Dec: blue [done]" in after, after)
check("11c open-ask line counts only what is left", "OPEN ASKS (1): Cart fix" in out, out)
check("11c ledger time stamp kept (the message stays unsaved)", abs(os.path.getmtime(G11) - (now - 3600)) < 2, os.path.getmtime(G11))
rc, out, err = hook("start", {"session_id": SID_A, "source": "startup"}, host=HOST_A)
check("11c ... so start still lists that message", "how is the cart?" in out, out[:400])
open(G11, "a").write("")
with open(G11, "w") as fh:
    fh.write(after.replace("[working] runner on it", "[done] fixed"))
hook("prompt", {"session_id": SID_A, "prompt": "thanks"}, host=HOST_A)
arch2 = read(A11)
check("11c a second move the same day reuses the heading", arch2.count("done asks (moved by the hook)") == 1 and "Cart fix" in arch2 and "Cart fix" not in read(G11), arch2[-300:])

# 12 no app id (terminal): no empty link
rc, out, err = run(HOOK, ["init", "term-piece", "Terminal", "piece"], "hhhhhhhh-1111-2222", None)
t = read(ledger("term-piece"))
check("12 no app id: no '(#)' link", rc == 0 and "(#)" not in t and "no app link" in t, t[:400])

# 13 inbox rotation, duplicate guard, inbox command
for n in range(205):
    hook("prompt", {"session_id": "hhhhhhhh-1111-2222", "prompt": f"message {n}"})
ib = [l for l in read(os.path.join(ROOT, "term-piece", "inbox.md")).splitlines() if l.startswith("- 20")]
old = read(os.path.join(ROOT, "term-piece", "inbox-old.md")).splitlines()
check("13 inbox keeps the newest lines and archives the rest", 150 <= len(ib) <= 200 and len(ib) + len(old) == 205 and ib[-1].endswith("message 204"), (len(ib), len(old)))
hook("prompt", {"session_id": "hhhhhhhh-1111-2222", "prompt": "message 204"})
ib2 = [l for l in read(os.path.join(ROOT, "term-piece", "inbox.md")).splitlines() if l.startswith("- 20")]
check("13 the same message twice within seconds is saved once", len(ib2) == len(ib), (len(ib), len(ib2)))
rc, out, err = run(HOOK, ["inbox", "3"], "hhhhhhhh-1111-2222", None)
check("13 inbox 3 prints the last three", out.strip().splitlines()[-1].endswith("message 204") and len(out.strip().splitlines()) == 3, out)
rc, out, err = run(HOOK, ["find", "terminal"], None, None)
check("13 find matches by title", out.startswith("term-piece | Terminal piece | active"), out)
rc, out, err = run(HOOK, ["find", "zzzz"], None, None)
check("13 find with no match says so", "no orchestrator ledger matches" in out, out)

# 13b precompact instructions only for orchestrators
rc, out, err = hook("precompact", {"session_id": SID_A, "trigger": "auto"}, host=HOST_A)
check("13b precompact names the ledger for an orchestrator", "~/.claude/orchestrators/mail-emails/ledger.md" in out and "isn't in the ledger yet" in out and "sources.md" in out and len(out) < 700, out)
rc, out, err = hook("precompact", {"session_id": "dddddddd-stranger", "trigger": "auto"}, host="app_dddddddd-9999")
check("13b precompact prints nothing for other sessions", out == "" and rc == 0, out)

# 13c the Stop hook never blocks a reply (gate removed in ; 'filed' is a harmless no-op
G = ledger("mail-emails")
gate_base = "<!-- orchestrator-sessions: " + SID_A + " " + HOST_A + " -->\n# Gate test\n\n## Asks\n- one\n\n## Needs you\n\n## Sessions\n- [cart](#app_x) · Opus/high · builds the cart · working\n"
open(G, "w").write(gate_base)
ib = os.path.join(ROOT, "mail-emails", "inbox.md")
if os.path.exists(ib):
    os.remove(ib)
def stop(payload=None, sid=SID_A, host=HOST_A, extra=None):
    d = {"session_id": sid, "stop_hook_active": False}
    d.update(payload or {})
    return run(HOOK, ["stop"], sid=None, host=host, stdin=json.dumps(d), extra=extra)
rc, out, err = stop()
check("13c stop: nothing printed, exit 0", out == "" and rc == 0, out)
hook("prompt", {"session_id": SID_A, "prompt": "please also make the badge blue"}, host=HOST_A)
os.utime(G, (now - 3600, now - 3600))
rc, out, err = stop()
check("13c an unsaved message never blocks the stop", out == "" and rc == 0 and "block" not in out, out)
open(G, "w").write(gate_base.replace("· working", "· needs input: bottom sheet or full screen?"))
rc, out, err = stop()
check("13c a waiting helper never blocks the stop", out == "" and rc == 0, out)
rc, out, err = stop(sid="dddddddd-stranger", host="app_dddddddd-9999")
check("13c other sessions: nothing", out == "" and rc == 0, out)
rc, out, err = run(HOOK, ["stop"], stdin="not json", host="app_dddddddd-9999")
check("13c broken input never blocks or errors", out == "" and rc == 0, out + err)
rc, out, err = run(HOOK, ["filed"], SID_A, HOST_A)
check("13c 'filed' is a harmless no-op", rc == 0 and "not needed" in out, out + err)

# 13g the message is saved when only the app id matches
open(G, "w").write(gate_base)
os.utime(G, (time.time() + 8, time.time() + 8))
hook("start", {"session_id": "eeeeeeee-new-after-clear", "source": "clear", "transcript_path": os.path.join(proj0, "eeeeeeee-new-after-clear.jsonl")}, host=HOST_A)
rc, out, err = hook("prompt", {"session_id": "eeeeeeee-new-after-clear", "prompt": "drop it"}, host=HOST_A)
check("13g after /clear (new session id, same app id) the message is still saved",
      "drop it" in read(ib), out)
rc, out, err = hook("prompt", {"session_id": SID_A, "prompt": "drop it too"}, host=None)
check("13g with only the Claude Code session id the message is saved", "drop it too" in read(ib), out)
os.utime(G, (time.time() + 9, time.time() + 9))
os.makedirs(os.path.join(ROOT, "empty-piece"), exist_ok=True)
open(os.path.join(ROOT, "empty-piece", "ledger.md"), "w").write("<!-- orchestrator-sessions: ffffffff-1111-2222 -->\n# Empty\n\n## Setup\n- Status: active · Started: 2026-12-01 · Pruned: 2026-12-01\n")
rc, out, err = run(HOOK, ["inbox"], "ffffffff-1111-2222", None)
check("13g an empty inbox says the hooks may not be running and what to do", "hooks are not running" in out and "restarting the Claude app loads them" in out, out)
check("13g an empty inbox does not push a hand-over", "hand over" not in out.lower() and "fresh session" not in out.lower(), out)

# 13d helper rules
rc, out, err = run(HOOK, ["subagent"], host=HOST_A, stdin=json.dumps({"session_id": SID_A, "agent_type": "general-purpose"}))
j = json.loads(out) if out.strip().startswith("{") else {}
ctxt = j.get("hookSpecificOutput", {}).get("additionalContext", "")
check("13d an orchestrator's subagent gets the helper rules", j.get("hookSpecificOutput", {}).get("hookEventName") == "SubagentStart"
      and ctxt.startswith("HELPER RULES") and "Never wait for the user" in ctxt and "7. Blocked" in ctxt and len(ctxt) < 1300, out[:200])
rc, out, err = run(HOOK, ["subagent"], host="app_dddddddd-9999", stdin=json.dumps({"session_id": "dddddddd-stranger"}), extra={"CLAUDE_CODE_CHILD_SESSION": "1"})
check("13d a helper session's subagent gets nothing by default", out == "", out[:120])
profile("- Helper rules in all app sessions: yes\n")
rc, out, err = run(HOOK, ["subagent"], host="app_dddddddd-9999", stdin=json.dumps({"session_id": "dddddddd-stranger"}), extra={"CLAUDE_CODE_CHILD_SESSION": "1"})
check("13d ... and gets the rules when the profile says so", "HELPER RULES" in out, out[:120])
profile(None)
rc, out, err = run(HOOK, ["subagent"], host="app_dddddddd-9999", stdin=json.dumps({"session_id": "dddddddd-stranger"}))
check("13d a plain session's subagent gets nothing", out == "", out[:120])
rc, out, err = run(HOOK, ["start"], host="app_dddddddd-9999", stdin=json.dumps({"session_id": "dddddddd-stranger", "source": "startup"}), extra={"CLAUDE_CODE_CHILD_SESSION": "1"})
check("13d an unknown child session gets no helper rules at start (leads have CHILD_SESSION=1 too)", out == "", out[:120])
rc, out, err = run(HOOK, ["start"], host="app_dddddddd-9999", stdin=json.dumps({"session_id": "dddddddd-stranger", "source": "startup"}))
check("13d a plain session still gets nothing at start", out == "", out[:120])
rc, out, err = run(HOOK, ["start"], host=HOST_A, stdin=json.dumps({"session_id": SID_A, "source": "startup"}), extra={"CLAUDE_CODE_CHILD_SESSION": "1"})
check("13d an orchestrator that is also a child gets its ledger, not helper rules", out.startswith("ORCHESTRATOR LEDGER") and "HELPER RULES" not in out, out[:120])

# 13d2 a hand-over lead: init prints the ledger and the unsaved messages; not told it is a helper
SID_C, HOST_C = "cccccccc-5555-6666", "app_cccccccc-0000"
SID_D, HOST_D = "dddddddd-5555-6666", "app_dddddddd-1111"
run(HOOK, ["init", "ho-piece", "Hand-over piece"], SID_C, HOST_C)
time.sleep(0.05)
hook("prompt", {"session_id": SID_C, "prompt": "please also tidy the footer"}, host=HOST_C)
rc, out, err = run(HOOK, ["init", "ho-piece"], SID_D, HOST_D)
check("13d2 init on an existing ledger prints it after registering",
      rc == 0 and "registered this session" in out and "ORCHESTRATOR LEDGER (~/.claude/orchestrators/ho-piece/ledger.md)" in out
      and "# Hand-over piece" in out and len(out) < 9900, out[:300])
check("13d2 init also prints the unsaved messages", "MESSAGES FROM THE USER SINCE THE LEDGER WAS LAST SAVED: 1" in out and "please also tidy the footer" in out, out[:400])
rc, out2, err = hook("stop", {"session_id": SID_D}, host=HOST_D)
check("13d2 the stop hook stays silent for a new lead too", out2 == "", out2[:200])
rc, out, err = run(HOOK, ["init", "ho-piece"], SID_D, HOST_D)
check("13d2 init again prints the ledger too", "already registered" in out and "# Hand-over piece" in out, out[:200])
child = {"CLAUDE_CODE_CHILD_SESSION": "1"}
for prompt in ("/orchestrator resume ho-piece", "/orchestrator Jar labels", "<command-name>/orchestrator</command-name>", "/orchestrator:orchestrator resume x", "/showrunner:orchestrator resume x"):
    rc, out, err = run(HOOK, ["prompt"], host="app_eeeeeeee-2222", stdin=json.dumps({"session_id": "eeeeeeee-new-lead", "prompt": prompt}), extra=child)
    check(f"13d2 child session starting with {prompt[:28]!r}: nothing to take back ", out == "", out[:200])
rc, out, err = run(HOOK, ["prompt"], host="app_eeeeeeee-2222", stdin=json.dumps({"session_id": "eeeeeeee-new-lead", "prompt": "fix the footer; see /orchestrator docs"}), extra=child)
check("13d2 a helper's ordinary prompt gets nothing", out == "", out[:120])
rc, out, err = run(HOOK, ["prompt"], host="app_eeeeeeee-2222", stdin=json.dumps({"session_id": "eeeeeeee-new-lead", "prompt": "/orchestrator resume ho-piece"}))
check("13d2 a plain (non-child) session gets nothing on /orchestrator", out == "", out[:120])

# 13e the same hook registered twice prints once; ORCH_HOME moves the ledgers
dd = {"ORCH_NO_DEDUPE": ""}
ASKS_MARK = os.path.join(ROOT, "mail-emails", ".asks")
def clear_mark():
    if os.path.exists(ASKS_MARK):
        os.remove(ASKS_MARK)
a = run(HOOK, ["start"], host=HOST_A, stdin=json.dumps({"session_id": SID_A, "source": "resume"}), extra=dd)[1]
b = run(HOOK, ["start"], host=HOST_A, stdin=json.dumps({"session_id": SID_A, "source": "resume"}), extra=dd)[1]
c = run(HOOK, ["start"], host=HOST_A, stdin=json.dumps({"session_id": SID_A, "source": "compact"}), extra=dd)[1]
check("13e a second identical start within 3 s prints nothing; a different one prints", a.startswith("ORCHESTRATOR LEDGER") and b == "" and c.startswith("ORCHESTRATOR LEDGER"), (a[:30], b[:30], c[:30]))
clear_mark()
a = run(HOOK, ["prompt"], host=HOST_A, stdin=json.dumps({"session_id": SID_A, "prompt": "double hook test", "prompt_id": "p1"}), extra=dd)[1]
clear_mark()
b = run(HOOK, ["prompt"], host=HOST_A, stdin=json.dumps({"session_id": SID_A, "prompt": "double hook test", "prompt_id": "p1"}), extra=dd)[1]
n_saved = read(os.path.join(ROOT, "mail-emails", "inbox.md")).count("double hook test")
check("13e a doubled prompt hook prints once and saves once", a != "" and b == "" and n_saved == 1, (a[:40], b[:40], n_saved))
procs = [subprocess.Popen([sys.executable, "-I", HOOK, "prompt"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                          env={"HOME": home, "PATH": os.environ["PATH"], "TMPDIR": home, "CLAUDE_CODE_HOST_SESSION_ID": HOST_A}, cwd=home) for _ in range(6)]
payload = json.dumps({"session_id": SID_A, "prompt": "six hooks at the same instant", "prompt_id": "p2"})
clear_mark()
for pr in procs:
    pr.stdin.write(payload); pr.stdin.close()
outs = [pr.stdout.read() for pr in procs]
for pr in procs:
    pr.wait()
check("13e six identical hooks started together: exactly one prints and one line is saved",
      sum(1 for o in outs if o.strip()) == 1 and read(os.path.join(ROOT, "mail-emails", "inbox.md")).count("six hooks at the same instant") == 1,
      [len(o) for o in outs])
other = os.path.join(home, "elsewhere")
rc, out, err = run(HOOK, ["init", "moved-piece", "Moved"], "iiiiiiii-1111-2222", None, extra={"ORCH_HOME": other})
check("13e ORCH_HOME moves the ledger folder", os.path.exists(os.path.join(other, "moved-piece", "ledger.md")) and not os.path.exists(os.path.join(ROOT, "moved-piece")), out + err)

# 14 speed
t0 = time.time()
hook("prompt", {"session_id": SID_A, "prompt": "speed"}, host=HOST_A)
dt = time.time() - t0
check("14 prompt hook runs in under 0.5 s", dt < 0.5, round(dt, 3))

# 15 ctx.py
proj = os.path.join(home, ".claude", "projects", "-fake")
os.makedirs(proj)
def transcript(sid, n):
    with open(os.path.join(proj, sid + ".jsonl"), "w") as fh:
        fh.write(json.dumps({"type": "user", "message": {"content": "hi"}}) + "\n")
        fh.write(json.dumps({"type": "assistant", "isSidechain": True, "message": {"usage": {"input_tokens": 999999}}}) + "\n")
        fh.write("not json\n")
        fh.write(json.dumps({"type": "assistant", "message": {"usage": {"input_tokens": 2000, "cache_read_input_tokens": n - 12000, "cache_creation_input_tokens": 10000}}}) + "\n")
transcript("ctx-1", 212000)
def ctx(args, win=None, extra=None):
    e = dict(extra or {})
    if win:
        e["CLAUDE_CODE_AUTO_COMPACT_WINDOW"] = win
    rc, out, err = run(CTX, args, extra=e)
    try:
        return rc, json.loads(out or err)
    except ValueError:
        return rc, {"raw": out + err}
rc, j = ctx(["ctx-1"], "260000")
check("15 260K window: 212K context, compaction at 227K, 15K to go", j.get("context_tokens") == 212000 and j.get("compaction_at") == 227000 and j.get("tokens_to_compaction") == 15000, j)
check("15 ctx.py is informational: no action or hand-over fields", "action" not in j and not any("hand" in k for k in j) and "informational" in j.get("note", ""), j)
rc, j = ctx(["ctx-1"], "1M")
check("15 1M window: compaction at 967K, 21 percent", j.get("window") == 1000000 and j.get("compaction_at") == 967000 and j.get("percent_of_window") == 21, j)
rc, j = ctx(["ctx-1"], "200000")
check("15 past the compaction point: tokens_to_compaction is 0, no advice", j.get("tokens_to_compaction") == 0 and "action" not in j, j)
rc, j = ctx(["ctx-1"], "260k")
check("15 '260k' is read as 260,000", j.get("window") == 260000, j)
rc, j = ctx(["ctx-1"])
check("15 no setting: default 400K window", j.get("window") == 400000 and j.get("compaction_at") == 367000 and "default" in j.get("window_source", ""), j)
rc, j = ctx(["ctx-1"], "200")
check("15 a bare 200 is ignored (default used)", j.get("window") == 400000, j)
rc, j = ctx(["ctx-1"], "1M", {"ORCH_HANDOVER_AT": "200000"})
check("15 ORCH_HANDOVER_AT is ignored now", "action" not in j and j.get("compaction_at") == 967000, j)
with open(os.path.join(proj, "ctx-big.jsonl"), "w") as fh:
    fh.write(json.dumps({"type": "assistant", "message": {"usage": {"input_tokens": 1}}}) + "\n")
    fh.write((json.dumps({"type": "user", "message": {"content": "z" * 1000}}) + "\n") * 4000)
    fh.write(json.dumps({"type": "assistant", "message": {"usage": {"input_tokens": 5000}}}) + "\n")
rc, j = ctx(["ctx-big"], "1M")
check("15 a 4 MB transcript: the last usage is read from the tail", j.get("context_tokens") == 5000, j)
rc, j = ctx(["nope"], "1M")
check("15 missing transcript: clean JSON error, exit 1", rc == 1 and j.get("error") == "transcript not found", j)

# 16 asks close: [review] gets a stamp, closes after 24 h; OPEN ASKS counts only open work 
import datetime as _dt
R16 = ledger("mail-emails")
A16 = os.path.join(ROOT, "mail-emails", "archive.md")
old_stamp = (_dt.datetime.now() - _dt.timedelta(hours=25)).strftime("%Y-%m-%d %H:%M")
new_stamp = (_dt.datetime.now() - _dt.timedelta(hours=2)).strftime("%Y-%m-%d %H:%M")
open(R16, "w").write("<!-- orchestrator-sessions: " + SID_A + " " + HOST_A + " -->\n# Close test\n\n## Setup\n- Status: active · Pruned: 2099-01-01\n\n"
                     "## Asks\n- **Bare review (13 Dec):** [review] PNG seen\n"
                     f"- **Old review (11 Dec):** [review {old_stamp}] shipped\n"
                     f"- **Fresh review (13 Dec):** [review {new_stamp}] on the phone\n"
                     "- **Todo one (13 Dec):** [todo] next up\n- **Working one (13 Dec):** [working] runner on it\n"
                     "- **Waiting one (13 Dec):** [needs you] colour pick\n- **Untagged one (13 Dec):** no tag yet\n\n## Now\n")
os.utime(R16, (now - 3600, now - 3600))
rc, out, err = hook("prompt", {"session_id": SID_A, "prompt": "status?"}, host=HOST_A)
after, arch = read(R16), read(A16)
check("16 a bare [review] gets a time stamp", re.search(r"Bare review \(13 Dec\):\*\* \[review \d{4}-\d{2}-\d{2} \d{2}:\d{2}\]", after), after)
check("16 a [review] older than 24 h moves to archive.md, marked closed by the hook",
      "Old review" not in after and "Old review" in arch and "closed by the hook: 24 h in review" in arch, (after, arch[-300:]))
check("16 a [review] under 24 h stays", "Fresh review" in after and "Fresh review" not in arch, after)
out = "\n".join(l for l in out.split("\n") if not l.startswith("STATUS ASK"))  # "status ..." also earns the status line
check("16 OPEN ASKS counts todo, working, needs you (and untagged), not review",
      out.startswith("OPEN ASKS (4):") and "review" not in out.split("\n")[0].lower() and "Todo one" in out and "Waiting one" in out, out)
check("16 tidying keeps the ledger time stamp", abs(os.path.getmtime(R16) - (now - 3600)) < 2, os.path.getmtime(R16))
rc, out, err = hook("prompt", {"session_id": SID_A, "prompt": "status again"}, host=HOST_A)
check("16 a stamped [review] is not stamped twice", read(R16).count("[review ") == 2, read(R16))
open(R16, "w").write(read(R16).replace("[todo]", "[review]").replace("[working]", "[done]").replace("[needs you]", "[review]").replace("no tag yet", "[review] seen"))
rc, out, err = hook("prompt", {"session_id": SID_A, "prompt": "and now?"}, host=HOST_A)
check("16 nothing open: no OPEN ASKS line", "OPEN ASKS" not in out, out)

# 17 Decisions keep the last 10; older ones move to archive.md
open(R16, "w").write("<!-- orchestrator-sessions: " + SID_A + " " + HOST_A + " -->\n# Dec test\n\n## Setup\n- Status: active · Pruned: 2099-01-01\n\n"
                     "## Asks\n\n## Decisions\n<!-- comment stays -->\n" + "".join(f"- 1{i:02d} Dec: decision D{i:02d}\n" for i in range(13)))
hook("prompt", {"session_id": SID_A, "prompt": "ok"}, host=HOST_A)
after, arch = read(R16), read(A16)
check("17 Decisions: the last 10 stay, the 3 oldest move to archive.md",
      all(f"D{i:02d}" in after for i in range(3, 13)) and not any(f"D{i:02d}" in after for i in range(3))
      and all(f"decision D{i:02d}" in arch for i in range(3)) and "older decisions (moved by the hook)" in arch
      and "<!-- comment stays -->" in after, (after, arch[-300:]))
hook("prompt", {"session_id": SID_A, "prompt": "ok again"}, host=HOST_A)
check("17 10 decisions: nothing more moves", sum(1 for l in read(R16).splitlines() if l.startswith("- 1")) == 10, read(R16))

# 18 the New day note fires once a day, not on every message
open(R16, "w").write("<!-- orchestrator-sessions: " + SID_A + " " + HOST_A + " -->\n# Day test\n\n## Setup\n- Status: active · Pruned: 2026-01-01\n\n## Asks\n- **One (13 Dec):** [working] x\n")
mark = os.path.join(ROOT, "mail-emails", ".newday")
if os.path.exists(mark):
    os.remove(mark)
rc, out1, err = hook("prompt", {"session_id": SID_A, "prompt": "morning"}, host=HOST_A)
rc, out2, err = hook("prompt", {"session_id": SID_A, "prompt": "second of the day"}, host=HOST_A)
check("18 first message of the day: one New day note with get_usage", "New day" in out1 and "get_usage" in out1 and len(out1) <= 300, out1)
check("18 later messages that day: no New day note", "New day" not in out2, out2)

# 19 hooks fail safe: any error means exit 0 and no output
for cmd in ("start", "prompt", "precompact", "subagent", "stop"):
    rc, out, err = run(HOOK, [cmd], SID_A, HOST_A, stdin=json.dumps({"session_id": SID_A, "prompt": "x"}), extra={"ORCH_TEST_FAIL": cmd})
    check(f"19 {cmd}: an error inside the hook gives exit 0, no output", rc == 0 and out == "", (rc, out, err))
rc, out, err = run(HOOK, ["prompt"], SID_A, HOST_A, stdin="{not json")
check("19 broken JSON on stdin: exit 0", rc == 0, (rc, err))
cmds = [h["command"] for ev in json.load(open(HOOKS_JSON))["hooks"].values() for g in ev for h in g["hooks"]]
check("19 every hook command ends in '|| true', except the wake-up (36, 66)", all(c.endswith("|| true") or c.endswith(" wait") for c in cmds) and len(cmds) == 9, cmds)
ps = [subprocess.run(["/bin/sh", "-c", c.replace("${CLAUDE_PLUGIN_ROOT}", os.path.join(home, "missing"))], capture_output=True, text=True) for c in cmds]
check("19 a missing script path still exits 0 with no output", all((p.returncode, p.stdout, p.stderr) == (0, "", "") for p in ps), ps)

# 37 inbox lines name the sending session; old lines without a tag still count
ib37 = os.path.join(ROOT, "mail-emails", "inbox.md")
before37 = read(ib37)
hook("prompt", {"session_id": SID_A, "prompt": "tagged line test", "prompt_id": "t37"}, host=HOST_A)
line37 = [l for l in read(ib37).splitlines() if "tagged line test" in l]
check("37 a saved line carries the session tag [first 8 of session_id]", len(line37) == 1 and f" [{SID_A[:8]}] | tagged line test" in line37[0], line37)
txt37 = read(ib37)
open(ib37, "w").write(txt37 + "- 2099-01-01 00:00:00 | untagged future line\n")
rc, out, err = run(HOOK, ["inbox", "3"], SID_A, HOST_A)
check("37 inbox command lists tagged and old untagged lines", "tagged line test" in out and "untagged future line" in out, out)
lp37 = ledger("mail-emails")
rc, out, err = hook("start", {"session_id": SID_A, "source": "resume"}, host=HOST_A)
check("37 messages since the ledger was saved include an untagged line", "untagged future line" in out, out[:400])
hook("prompt", {"session_id": SID_A, "prompt": "same text twice"}, host=HOST_A)
hook("prompt", {"session_id": SID_A, "prompt": "same text twice"}, host=HOST_A)
check("37 text dedupe still works on tagged lines", read(ib37).count("same text twice") == 1, read(ib37)[-300:])
open(ib37, "w").write(before37)

# 38 a doubled hook whose first call crashes still prints once
dd38 = {"ORCH_NO_DEDUPE": ""}
pl38 = json.dumps({"session_id": SID_A, "source": "resume", "x38": 1})
a = run(HOOK, ["start"], host=HOST_A, stdin=json.dumps({"session_id": SID_A, "source": "clear"}), extra={**dd38, "ORCH_TEST_FAIL": "start"})[1]
b = run(HOOK, ["start"], host=HOST_A, stdin=json.dumps({"session_id": SID_A, "source": "clear"}), extra=dd38)[1]
c = run(HOOK, ["start"], host=HOST_A, stdin=json.dumps({"session_id": SID_A, "source": "clear"}), extra=dd38)[1]
check("38 first call crashes: the second prints, a third (winner done) prints nothing", a == "" and b.startswith("ORCHESTRATOR LEDGER") and c == "", (a[:30], b[:30], c[:30]))
env38 = {"HOME": home, "PATH": os.environ["PATH"], "TMPDIR": home, "CLAUDE_CODE_HOST_SESSION_ID": HOST_A}
pay38 = json.dumps({"session_id": SID_A, "source": "startup", "n": 38})
procs = []
for i in range(4):
    e = dict(env38, **({"ORCH_TEST_FAIL": "start"} if i % 2 == 0 else {}))
    procs.append(subprocess.Popen([sys.executable, "-I", HOOK, "start"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=e, cwd=home))
for pr in procs:
    pr.stdin.write(pay38); pr.stdin.close()
outs = [pr.stdout.read() for pr in procs]
for pr in procs:
    pr.wait()
check("38 four doubled calls at once, two crash: exactly one prints", sum(1 for o in outs if o.strip()) == 1, [len(o) for o in outs])

# 20 init refreshes an old ledger's Rules line; empty inbox wording; helper rules
open(R16, "w").write("<!-- orchestrator-sessions: " + SID_A + " " + HOST_A + " -->\n# Old rules\n\nOrchestrator ledger. Rules: the `orchestrator` skill (`~/.claude/skills/orchestrator/SKILL.md`).\n\n## Setup\n- Status: active · Started: 2026-12-01 · Pruned: 2099-01-01\n")
run(HOOK, ["init", "mail-emails"], SID_A, HOST_A)
check("20 init rewrites the old Rules line from the template", "~/.claude/skills/orchestrator" not in read(R16) and "Orchestrator ledger. Rules: the `orchestrator` skill (its `SKILL.md`)" in read(R16), read(R16)[:400])
os.makedirs(os.path.join(ROOT, "brand-new"), exist_ok=True)
open(os.path.join(ROOT, "brand-new", "ledger.md"), "w").write("<!-- orchestrator-sessions: gggggggg-1111-2222 -->\n# New\n\n## Setup\n- Status: active · Started: " + _dt.date.today().isoformat() + " · Pruned: x\n")
rc, out, err = run(HOOK, ["inbox"], "gggggggg-1111-2222", None)
check("20 an empty inbox on a ledger made today doesn't talk about restarts", "restart" not in out and "new" in out, out)
rc, out, err = hook("subagent", {"session_id": SID_A, "agent_id": "z1"}, host=HOST_A)
ctxt = json.loads(out)["hookSpecificOutput"]["additionalContext"] if out else ""
check("20 helper rules: report format from the brief, and answer the user if they write", "format your brief or agent file gives" in ctxt and "answer them normally" in ctxt, ctxt)

# 21 inbox-old.md is capped
ib21 = os.path.join(ROOT, "mail-emails", "inbox.md")
old21 = os.path.join(ROOT, "mail-emails", "inbox-old.md")
open(old21, "w").write("".join(f"- 2026-01-01 00:00:00 | old {i}\n" for i in range(2500)))
open(ib21, "w").write("# Inbox\n\n" + "".join(f"- 2026-12-01 00:00:{i % 60:02d} | m {i}\n" for i in range(200)))
hook("prompt", {"session_id": SID_A, "prompt": "one more"}, host=HOST_A)
check("21 inbox-old.md keeps at most 2,000 lines", len(read(old21).splitlines()) <= 2000 and "m 0" in read(old21), len(read(old21).splitlines()))

# ---- tests 22-36 ----
def fresh(slug, ids, body="## Setup\n- Status: active · Pruned: 2099-01-01\n\n## Asks\n- **One (13 Dec):** [working] x\n", sidecar=True):
    f = os.path.join(ROOT, slug)
    if os.path.exists(f):
        shutil.rmtree(f)
    os.makedirs(f)
    open(os.path.join(f, "ledger.md"), "w").write("<!-- orchestrator-sessions: " + " ".join(ids) + " -->\n# " + slug + "\n\n" + body)
    if sidecar:
        open(os.path.join(f, "sessions.txt"), "w").write(" ".join(ids) + "\n")
    return os.path.join(f, "ledger.md"), os.path.join(f, "inbox.md")

def iread(p):
    return read(p) if os.path.exists(p) else ""

P_SID, P_HOST = "pppppppp-1111-2222", "app_pppppppp-0000"
PL, PI = fresh("parent-piece", [P_SID, P_HOST])

# 22 a nested `claude -p` (helper, plugin-sync job) inherits the parent's env ids: never the orchestrator
child_env = {"CLAUDE_CODE_SESSION_ID": P_SID}
for src in ("startup", "resume"):
    rc, out, err = run(HOOK, ["start"], host=P_HOST, stdin=json.dumps({"session_id": "kid00000-aaaa", "source": src, "cwd": "/elsewhere"}), extra=child_env)
    check(f"22 nested process start ({src}) with the parent's env ids: no ledger", out == "" and rc == 0, out[:120])
rc, out, err = run(HOOK, ["prompt"], host=P_HOST, stdin=json.dumps({"session_id": "kid00000-aaaa", "prompt": "Reply with: ok"}), extra=child_env)
check("22 nested process prompt: nothing printed, nothing saved in the parent's inbox", out == "" and "Reply with" not in iread(PI), out)
rc, out, err = run(HOOK, ["start"], host=P_HOST, stdin=json.dumps({"session_id": "kid00000-aaaa", "source": "clear"}), extra=child_env)
check("22 nested process start (clear, no transcript): no ledger", out == "", out[:120])
check("22 nested process: not registered in the parent's ledger", "kid00000" not in read(PL) and "kid00000" not in read(os.path.join(ROOT, "parent-piece", "sessions.txt")))
rc, out, err = run(HOOK, ["subagent"], host=P_HOST, stdin=json.dumps({"session_id": "kid00000-aaaa"}), extra=child_env)
check("22 nested process subagent: no helper rules from the parent's ids", out == "", out[:80])

# 23 /clear in the app: re-registered only when the project folder matches
projA = os.path.join(home, ".claude", "projects", "-proj-a")
projB = os.path.join(home, ".claude", "projects", "-proj-b")
os.makedirs(projA); os.makedirs(projB)
open(os.path.join(projA, P_SID + ".jsonl"), "w").write("{}\n")
open(os.path.join(projB, "newb0000-1111.jsonl"), "w").write("{}\n")
rc, out, err = hook("start", {"session_id": "newb0000-1111", "source": "clear", "transcript_path": os.path.join(projB, "newb0000-1111.jsonl")}, host=P_HOST)
check("23 /clear with the app id but another project folder: not attached", out == "" and "newb0000" not in read(PL), out[:120])
open(os.path.join(projA, "newa0000-1111.jsonl"), "w").write("{}\n")
rc, out, err = hook("start", {"session_id": "newa0000-1111", "source": "clear", "transcript_path": os.path.join(projA, "newa0000-1111.jsonl")}, host=P_HOST)
check("23 /clear in the same project: ledger printed and the new id registered", "# parent-piece" in out and "newa0000-1111" in read(PL).split("\n", 1)[0]
      and "newa0000-1111" in read(os.path.join(ROOT, "parent-piece", "sessions.txt")), out[:200])
rc, out, err = hook("prompt", {"session_id": "newa0000-1111", "prompt": "after clear"}, host=P_HOST)
check("23 ... and the next message is saved", "after clear" in iread(PI), out)

open(os.path.join(projA, "resu0000-1111.jsonl"), "w").write(json.dumps({"sessionId": P_SID, "type": "user"}) + "\n")
rc, out, err = hook("start", {"session_id": "resu0000-1111", "source": "resume", "transcript_path": os.path.join(projA, "resu0000-1111.jsonl")})
check("23 a resume under a new id (old history in its transcript): found and registered", "# parent-piece" in out and "resu0000-1111" in read(PL).split("\n", 1)[0], out[:120])
open(os.path.join(projA, "resu9999-1111.jsonl"), "w").write("{}\n")
rc, out, err = hook("start", {"session_id": "resu9999-1111", "source": "resume", "transcript_path": os.path.join(projA, "resu9999-1111.jsonl")}, host=P_HOST)
check("23 a resume of some other session in that folder: not attached", out == "", out[:120])

# 24 /clear in a terminal (no app id): found through the previous transcript in the same folder
T_SID = "tttttttt-1111-2222"
TL, TI = fresh("term-clear", [T_SID])
projT = os.path.join(home, ".claude", "projects", "-proj-t")
os.makedirs(projT)
open(os.path.join(projT, T_SID + ".jsonl"), "w").write("{}\n")
open(os.path.join(projT, "tnew0000-1111.jsonl"), "w").write("{}\n")
rc, out, err = hook("start", {"session_id": "tnew0000-1111", "source": "clear", "transcript_path": os.path.join(projT, "tnew0000-1111.jsonl")})
check("24 terminal /clear: ledger found again and the new id registered", "# term-clear" in out and "tnew0000-1111" in read(TL).split("\n", 1)[0], out[:200])
rc, out, err = hook("start", {"session_id": "tnew9999-1111", "source": "startup", "transcript_path": os.path.join(projT, "tnew9999-1111.jsonl")})
check("24 a fresh start in that folder is not attached", out == "", out[:120])

# 25 a damaged registration line never turns things off silently
DS = "dmgdmgdm-1111-2222"
DL, DI = fresh("damaged", [DS])
open(DL, "w").write("\n<!-- orchestrator-sessions: " + DS + " -->\n# damaged\n\n## Asks\n- **One (13 Dec):** x\n")
rc, out, err = hook("start", {"session_id": DS, "source": "startup"})
check("25 a blank line above the registration line: still found", "# damaged" in out, out[:120])
open(DL, "w").write("# damaged\n\n## Asks\n- **One (13 Dec):** x\n")
rc, out, err = hook("start", {"session_id": DS, "source": "startup"})
check("25 registration line deleted: found through sessions.txt, line restored, one NOTE line",
      "# damaged" in out and "NOTE: the ledger's registration line was missing" in out and read(DL).startswith("<!-- orchestrator-sessions: " + DS), out[:300])
open(DL, "w").write("")
rc, out, err = hook("start", {"session_id": DS, "source": "startup"})
check("25 empty ledger: one WARNING line naming it", out.startswith("WARNING:") and "is empty" in out and len(out.splitlines()) == 1, out)
rc, out, err = hook("prompt", {"session_id": DS, "prompt": "still saved"})
check("25 empty ledger: the message is still saved, prompt warns", "still saved" in iread(DI) and "is empty" in out and len(out) <= 300, out)
os.remove(DL)
rc, out, err = hook("start", {"session_id": DS, "source": "startup"})
check("25 deleted ledger: WARNING that it is missing", "is missing" in out, out)
fresh("damaged-old", [DS + "x"], sidecar=False)  # an old ledger without sessions.txt still works
rc, out, err = hook("start", {"session_id": DS + "x", "source": "startup"})
check("25 a ledger without sessions.txt is found and gets one", "# damaged-old" in out and os.path.exists(os.path.join(ROOT, "damaged-old", "sessions.txt")), out[:120])

# 26 two sessions writing one inbox at the same moment lose nothing
W1, W2 = "wwwwwwww-1111", "wwwwwwww-2222"
WL, WI = fresh("two-writers", [W1, W2])
for r in range(25):
    procs = []
    for sid in (W1, W2):
        pr = subprocess.Popen([sys.executable, "-I", HOOK, "prompt"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                              env={"HOME": home, "PATH": os.environ["PATH"], "TMPDIR": home, "ORCH_NO_DEDUPE": "1"}, cwd=home)
        procs.append((pr, json.dumps({"session_id": sid, "prompt": f"round {r} from {sid[-4:]}"})))
    for pr, pl in procs:
        pr.stdin.write(pl); pr.stdin.close()
    for pr, _ in procs:
        pr.wait()
saved26 = [l for l in iread(WI).splitlines() if " | round " in l]
check("26 50 simultaneous messages from two sessions: all 50 saved", len(saved26) == 50, len(saved26))
check("26 no temp files left behind", not [n for n in os.listdir(os.path.dirname(WI)) if n.endswith(".tmp")], os.listdir(os.path.dirname(WI)))

# 27 what the inbox keeps
ML, MI = fresh("msgs", ["mmmmmmmm-1111"])
hook("prompt", {"session_id": "mmmmmmmm-1111", "prompt": ""})
check("27 an image-only message is saved as a marker", "[image or empty message]" in iread(MI), iread(MI)[-200:])
hook("prompt", {"session_id": "mmmmmmmm-1111", "prompt": "<system-reminder>pasted</system-reminder> why did this show up?"})
check("27 a pasted <system-reminder> plus typed words is saved", "why did this show up?" in iread(MI))
hook("prompt", {"session_id": "mmmmmmmm-1111", "prompt": "<system-reminder>\nautomated only\n</system-reminder>"})
check("27 a bare <system-reminder> block is not saved", "automated only" not in iread(MI))
hook("prompt", {"session_id": "mmmmmmmm-1111", "prompt": "yes", "prompt_id": "y1"})
hook("prompt", {"session_id": "mmmmmmmm-1111", "prompt": "yes", "prompt_id": "y2"})
check("27 'yes' twice (two prompts) is saved twice", sum(1 for l in iread(MI).splitlines() if l.endswith("| yes")) == 2, iread(MI)[-200:])

# 28 inbox-old.md: never drops the last 30 days, private
old28 = os.path.join(ROOT, "msgs", "inbox-old.md")
recent = time.strftime("%Y-%m-%d", time.localtime(time.time() - 3 * 86400))
open(old28, "w").write("".join(f"- 2025-01-01 00:00:00 | ancient {i}\n" for i in range(100))
                      + "".join(f"- {recent} 00:00:00 | recent {i}\n" for i in range(2400)))
open(MI, "w").write("# Inbox\n\n" + "".join(f"- {recent} 01:00:00 | m {i}\n" for i in range(200)))
hook("prompt", {"session_id": "mmmmmmmm-1111", "prompt": "rotate now"})
o28 = read(old28)
check("28 inbox-old.md keeps every message of the last 30 days (over 2,000 lines if needed)",
      "recent 0\n" in o28 and "recent 2399" in o28 and "ancient" not in o28 and "| m 0" in o28, len(o28.splitlines()))
check("28 inbox-old.md is private (600)", stat.S_IMODE(os.stat(old28).st_mode) == 0o600)

# 29 unknown or retired subcommands: exit 0, nothing printed
for args in (["gate"], ["check"], []):
    rc, out, err = run(HOOK, args)
    check(f"29 subcommand {args or 'none'}: exit 0, no output at all", rc == 0 and out == "" and err == "", (rc, out, err[:80]))

# 30 sub-bullets don't count; a missing Pruned: still gets the daily note; asks line only when it changes
SL, SI = fresh("asks-piece", ["ssssssss-1111"], body="## Setup\n- Status: active\n\n## Asks\n- **First (12 Dec):** [todo] a\n  - a sub-bullet note\n- **Second (13 Dec):** [working] b\n")
rc, out1, err = hook("prompt", {"session_id": "ssssssss-1111", "prompt": "one"})
check("30 sub-bullets are not counted; newest ask first", "OPEN ASKS (2): Second (13 Dec); First (12 Dec)" in out1, out1)
check("30 no Pruned: line: the New day note still comes (once)", "New day" in out1, out1)
rc, out2, err = hook("prompt", {"session_id": "ssssssss-1111", "prompt": "two"})
check("30 nothing changed: the prompt hook prints nothing", out2 == "", out2)
open(SL, "a").write("- **Third (13 Dec):** [todo] c\n")
rc, out3, err = hook("prompt", {"session_id": "ssssssss-1111", "prompt": "three"})
check("30 a new ask: the line comes back", out3.startswith("OPEN ASKS (3): Third"), out3)

# 31 OVERDUE helpers
import datetime as _dt2
def at(h, m):
    d = _dt2.datetime.now().replace(hour=h, minute=m, second=0, microsecond=0)
    return str(d.timestamp())
def sess_ledger(lines):
    return fresh("due-piece", ["uuuuuuuu-1111"], body="## Setup\n- Status: active · Pruned: 2099-01-01\n\n## Asks\n\n## Sessions\n" + "".join(l + "\n" for l in lines))
UL, UI = sess_ledger(["- [hooks audit](#app_a) · runner · working · due 14:00",
                      "- [cart build](#app_b) · PR 12 · working · due 15:30",
                      "- [old check](#app_c) · finished [done] · working · due 13:00"])
def up(cmd, now_ts, payload=None):
    d = {"session_id": "uuuuuuuu-1111", "prompt": "hi", "source": "startup"}
    d.update(payload or {})
    return run(HOOK, [cmd], stdin=json.dumps(d), extra={"ORCH_TEST_NOW": now_ts})[1]
o = up("prompt", at(14, 20))
check("31 a working helper past its due time: one OVERDUE line", "OVERDUE: hooks audit (due 14:00). Look now (list_events or its files): if it waits on a question or a hung server, answer or stop it and finish its job from what it wrote." in o and len(plain(o)) <= 300, o)
check("31 not yet due and [done] lines: silent", "cart build" not in o and "old check" not in o, o)
o = up("prompt", at(14, 25), {"prompt": "again"})
check("31 the same OVERDUE line is not repeated within 30 minutes", "OVERDUE" not in o, o)
o = up("start", at(14, 25))
check("31 start always lists it", "OVERDUE: hooks audit (due 14:00)" in o and "cart build" not in o.split("# due-piece")[0], o[:400])
o = up("prompt", at(13, 50), {"prompt": "early"})
check("31 before the due time: nothing", "OVERDUE" not in o, o)
UL, UI = sess_ledger(["- [night job](#app_n) · working · due 23:50", "- [late start](#app_l) · working · due 00:20"])
o = up("start", at(0, 10))
check("31 past midnight: due 23:50 at 00:10 is overdue, due 00:20 is not", "OVERDUE: night job (due 23:50)" in o and "late start" not in o.split("# due-piece")[0], o[:400])
o = up("start", at(23, 55))
check("31 before midnight: due 00:20 at 23:55 is not yet due", "OVERDUE: late start" not in o and "OVERDUE: night job" in o, o[:400])

# 31b "expect HH:MM" (start + Expected) is OVERDUE 10 min later; `late` is the wake-up timer's command
UL, UI = sess_ledger(["- [cut-off build](#app_e) · working · expect 14:00",
                      "- [legacy](#app_g) · working · due 14:30"])
o = up("prompt", at(14, 5), {"prompt": "x1"})
check("31b expect 14:00 at 14:05: within the 10 min grace, silent", "OVERDUE" not in o, o)
o = up("prompt", at(14, 11), {"prompt": "x2"})
check("31b expect 14:00 at 14:11: OVERDUE (expected 14:00)", "OVERDUE: cut-off build (expected 14:00)." in o and "legacy" not in o and len(o) <= 300, o)
o = up("prompt", at(14, 20), {"prompt": "<task-notification>timer done</task-notification>"})
check("31b the same OVERDUE line is held for 30 min, also on a wake-up notice", "OVERDUE" not in o, o)
o = up("prompt", at(14, 40), {"prompt": "x3"})
check("31b an older due 14:30 line still counts at its own time", "OVERDUE: legacy (due 14:30)" in o, o)
UL, UI = sess_ledger(["- [cut-off build](#app_e) · working · expect 14:00"])
o = up("prompt", at(14, 12), {"prompt": "<task-notification>timer done</task-notification>"})
check("31b a wake-up notice alone prints OVERDUE", "OVERDUE: cut-off build (expected 14:00)" in o, o)
rc, o, e = run(HOOK, ["late", "due-piece"], extra={"ORCH_TEST_NOW": at(14, 11)})
check("31b late <slug>: prints the OVERDUE line", rc == 0 and o.startswith("OVERDUE: cut-off build (expected 14:00)"), o + e)
rc, o, e = run(HOOK, ["late", "due-piece"], extra={"ORCH_TEST_NOW": at(14, 9)})
check("31b late before expect + 10: on time", rc == 0 and o.startswith("on time"), o + e)
rc, o, e = run(HOOK, ["late"], sid="uuuuuuuu-1111", extra={"ORCH_TEST_NOW": at(14, 30)})
check("31b late with no slug uses this session's ledger", "OVERDUE: cut-off build" in o, o + e)
rc, o, e = run(HOOK, ["late", "due-piece", "--after", "0.001"], extra={"ORCH_TEST_NOW": at(14, 11)})
check("31b late --after: sleeps, then prints", rc == 0 and "OVERDUE: cut-off build (expected 14:00)" in o, o + e)
rc, o, e = run(HOOK, ["late", "no-such"], extra={"ORCH_TEST_NOW": at(14, 30)})
check("31b late of an unknown slug fails cleanly", rc != 0 and "no ledger" in e, o + e)

# 32 dedupe: keyed on prompt_id, so a double 3+ s later is still caught; strangers write no marker
QL, QI = fresh("dedupe-piece", ["qqqqqqqq-1111"])
mk = os.path.join(home, f"orch-hook-{os.getuid()}")
before = set(os.listdir(mk)) if os.path.exists(mk) else set()
run(HOOK, ["prompt"], stdin=json.dumps({"session_id": "zzzzzzzz-stranger", "prompt": "x", "prompt_id": "zz"}), extra={"ORCH_NO_DEDUPE": ""})
after = set(os.listdir(mk)) if os.path.exists(mk) else set()
check("32 an unregistered session writes no dedupe marker", after == before, after - before)
a = run(HOOK, ["prompt"], stdin=json.dumps({"session_id": "qqqqqqqq-1111", "prompt": "slow double", "prompt_id": "sd1"}), extra={"ORCH_NO_DEDUPE": ""})[1]
time.sleep(3.3)
os.remove(os.path.join(ROOT, "dedupe-piece", ".asks"))
b = run(HOOK, ["prompt"], stdin=json.dumps({"session_id": "qqqqqqqq-1111", "prompt": "slow double", "prompt_id": "sd1"}), extra={"ORCH_NO_DEDUPE": ""})[1]
check("32 the same prompt_id 3.3 s later: not printed or saved again", a != "" and b == "" and iread(QI).count("slow double") == 1, (a[:40], b[:40]))

# 33 debug log is capped
dbg = os.path.join(ROOT, "dedupe-piece", "debug-stdin")
open(dbg, "w").close()
open(dbg + ".log", "w").write("x" * 100 + "\n" + ("y" * 99 + "\n") * 11000)
hook("prompt", {"session_id": "qqqqqqqq-1111", "prompt": "log me"})
check("33 debug-stdin.log stays near 1 MB at most", os.path.getsize(dbg + ".log") < 1024 * 1024 and "log me" in read(dbg + ".log"), os.path.getsize(dbg + ".log"))

# 34 start output: a long header never pushes out the Read line
BL, BI = fresh("big-head", ["bbbbhead-1111"], body=sized(40 * 1024).split("\n", 2)[2])
open(BI, "w").write("# Inbox\n\n" + "".join(f"- 2099-01-01 00:00:0{i} | " + "long message " * 60 + f"{i}\n" for i in range(8)))
rc, out, err = hook("start", {"session_id": "bbbbhead-1111", "source": "compact"})
check("34 header plus a 40 KB ledger: under 9,500 characters, Read line last", len(out) <= 9500 and out.rstrip().splitlines()[-1].startswith("Ledger is ") and BL in out.rstrip().splitlines()[-1], (len(out), out[-200:]))

# 35 speed: median of 7 runs per hook under 200 ms (registered), and for a stranger
def median_ms(cmd, payload, n=7):
    ts = []
    for _ in range(n):
        t0 = time.perf_counter()
        run(HOOK, [cmd], stdin=json.dumps(payload))
        ts.append((time.perf_counter() - t0) * 1000)
    return sorted(ts)[n // 2]
timing = {c: round(median_ms(c, {"session_id": "qqqqqqqq-1111", "prompt": "speed", "source": "startup", "agent_id": "a"}))
          for c in ("start", "prompt", "precompact", "subagent", "stop", "pretool")}
timing["prompt (stranger)"] = round(median_ms("prompt", {"session_id": "zzzzzzzz-stranger", "prompt": "x"}))
print("      timings (ms, median of 7):", timing)
check("35 every hook runs in under 200 ms (median)", all(v < 200 for v in timing.values()), timing)

# 36 the plugin's hooks.json: every command fails safe; Stop is there for the What's running page only
hooks36 = json.load(open(HOOKS_JSON))["hooks"]
c36 = [h["command"] for ev in hooks36.values() for g in ev for h in g["hooks"]]
w36 = [h for ev in ("Stop", "SessionStart") for g in hooks36[ev] for h in g["hooks"] if h["command"].endswith(" wait")]
c36 = [c for c in c36 if not c.endswith(" wait")]
check("36 the wake-up: at Stop and at a resume, in the background, may end with code 2, and a missing run.sh is silent",
      len(w36) == 2 and all(h["async"] and h["asyncRewake"] and h["timeout"] > 86400 and '[ -f "$f" ] || exit 0' in h["command"] and "true" not in h["command"] for h in w36)
      and [g.get("matcher") for g in hooks36["SessionStart"]] == [None, "resume"], w36)
check("36 plugin hooks.json: seven more hooks with Stop, each ends in '|| true', PreToolUse only on Read|SendUserFile",
      len(c36) == 7 and " stop " in hooks36["Stop"][0]["hooks"][0]["command"] and all(c.endswith("|| true") for c in c36)
      and hooks36.get("PreToolUse", [{}])[0].get("matcher") == "Read|SendUserFile", c36)
m36 = hooks36.get("PostToolUse", [{}])[0].get("matcher", "")
check("36 PostToolUse 'posttool' matches Bash, Edit, Write, NotebookEdit, Read, Agent and mcp__ tools, not Grep",
      all(re.fullmatch(m36, t) for t in ("Bash", "Edit", "Write", "NotebookEdit", "Read", "Agent", "mcp__Claude_Browser__computer",
                                         "mcp__11aa22bb-aaaa__search")) and not re.fullmatch(m36, "Grep")
      and "posttool" in hooks36.get("PostToolUse", [{}])[0].get("hooks", [{}])[0].get("command", ""), m36)

# ---- tests 37-43 ----
import struct, zlib
def png(path, w, h):
    raw = b"".join(b"\x00" + b"\x00" * (w * 3) for _ in range(1))  # header is all the hook reads
    with open(path, "wb") as fh:
        fh.write(b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
                 + b"\0\0\0\0" + struct.pack(">I", len(raw)) + b"IDAT" + zlib.compress(raw) + b"\0" * 12)
    return path

S_SID = "ssssssss-1111-2222"
SL, SI = fresh("sources-piece", [S_SID])
SRC = os.path.join(ROOT, "sources-piece", "sources.md")
open(SRC, "w").write("# s: sources\n\n## Old pin ask (13 Dec) [done]\n- The user's words: \"OLDDONE\"\n\n"
                     "## Map pin (14 Dec)\n- Source: Sam 10:42: \"I typed a second address and the pin stayed on the first\"\n"
                     "- The case that must work: typed address moves the pin\n")
rc, out, err = hook("start", {"session_id": S_SID, "source": "compact"})
check("37 start after compaction reprints open sources.md entries word for word, not [done] ones",
      "SOURCES (" in out and "pin stayed on the first" in out and "OLDDONE" not in out and len(out) <= 9500, out[-400:])
open(SRC, "a").write("".join(f"\n## Ask {i} (15 Dec)\n- The user's words: \"" + "w" * 300 + f"{i}\"\n" for i in range(20)))
rc, out, err = hook("start", {"session_id": S_SID, "source": "compact"})
check("37b many sources: newest first within the cap, older ones named with the path", "w19\"" in out and "older entr" in out
      and "sources.md" in out.splitlines()[-1] and len(out) <= 9500, (len(out), out[-300:]))
BL2, _ = fresh("big-sources", ["bigsrc00-1111"], body=sized(40 * 1024).split("\n", 2)[2])
open(os.path.join(ROOT, "big-sources", "sources.md"), "w").write("# s\n\n## Pin (14 Dec)\n- Source: \"PINQUOTE\"\n")
rc, out, err = hook("start", {"session_id": "bigsrc00-1111", "source": "compact"})
check("37c a 40 KB ledger still leaves room for the sources, all under 9,500", "PINQUOTE" in out and BL2 in out and len(out) <= 9500, len(out))
rc, out, err = run(HOOK, ["init", "new-src-piece", "New"], "nsrc0000-1111", "app_nsrc")
check("37d init writes sources.md from the template", os.path.exists(os.path.join(ROOT, "new-src-piece", "sources.md"))
      and "word-for-word" in read(os.path.join(ROOT, "new-src-piece", "sources.md")).lower(), out + err)

rc, out, err = hook("prompt", {"session_id": S_SID, "prompt": "What's the status on that?"})
check("38 a status ask gets the STATUS ASK line first", out.startswith("STATUS ASK") and len(plain(out)) <= 300, out)
rc, out, err = hook("prompt", {"session_id": S_SID, "prompt": "make the card smaller"})
check("38b an ordinary message gets no status line", "STATUS ASK" not in out, out)

fake = os.path.join(home, "fake-sips")
open(fake, "w").write("#!/bin/sh\n# args: -Z n -s format png IN --out OUT\ncp \"$6\" \"$8\"\n")
os.chmod(fake, 0o755)
big = png(os.path.join(home, "board-big.png"), 4220, 2736)
small = png(os.path.join(home, "strip-small.png"), 780, 400)
def pre(payload, extra=None):
    return run(HOOK, ["pretool"], stdin=json.dumps(payload), extra=dict({"ORCH_SIPS": fake}, **(extra or {})))
rc, out, err = pre({"session_id": S_SID, "tool_name": "Read", "tool_input": {"file_path": big, "limit": 5}})
j = json.loads(out) if out.strip().startswith("{") else {}
hso = j.get("hookSpecificOutput", {})
newp = hso.get("updatedInput", {}).get("file_path", "")
prev = re.search(r"(/\S+\.previews/\S+\.png)", newp)
check("39 lead Reads a 4220 px board: allowed in the same call, file_path swapped to a downscaled copy that exists",
      hso.get("permissionDecision") == "allow" and ".previews" in newp and os.path.exists(newp)
      and hso.get("updatedInput", {}).get("limit") == 5, out + err)
rc, out, err = pre({"session_id": S_SID, "tool_name": "Read", "tool_input": {"file_path": small}})
check("39b a small picture is read as it is", out == "" and rc == 0, out)
rc, out, err = pre({"session_id": S_SID, "agent_id": "a1", "tool_name": "Read", "tool_input": {"file_path": big}})
check("39c a helper (agent_id) keeps full-size pictures", out == "", out)
rc, out, err = pre({"session_id": "zzzzzzzz-stranger", "tool_name": "Read", "tool_input": {"file_path": big}})
check("39d other sessions: nothing", out == "", out)
rc, out, err = pre({"session_id": S_SID, "tool_name": "Read", "tool_input": {"file_path": big}},
                   extra={"ORCH_SIPS": "/nonexistent-sips"})
check("39e no sips and no preview yet: the Read goes ahead (fail safe)", rc == 0 and (out == "" or "previews" in out), out)

tp = os.path.join(home, "lead.jsonl")
def tline(name, inp):
    return json.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "t", "name": name, "input": inp}]}}) + "\n"
open(tp, "w").write(tline("Read", {"file_path": small}))
send = {"session_id": S_SID, "tool_name": "SendUserFile", "transcript_path": tp, "tool_input": {"files": [small, big]}}
rc, out, err = pre(send)
check("40 sending the original of a big picture read through its copy goes ahead (seen list), no transcript Read of it needed", out == "", out)
other = png(os.path.join(home, "never-opened.png"), 600, 400)
rc, out, err = pre(dict(send, tool_input={"files": [other]}))
check("40c a picture never opened at all: refused, one line that says what to do", '"deny"' in out and "never-opened.png" in out
      and "Read " in out and "then send again" in out and "\\n" not in out, out)
rc, out, err = pre(dict(send, transcript_path=os.path.join(home, "missing.jsonl"), tool_input={"files": [other]}))
check("40d no readable transcript: nothing refused (fail safe)", out == "", out)
rc, out, err = pre(dict(send, tool_input={"files": [os.path.join(home, "notes.pdf")]}))
check("40e non-pictures are not checked", out == "", out)

rc, out, err = run(HOOK, ["subagent"], stdin=json.dumps({"session_id": S_SID, "agent_type": "general-purpose"}))
check("41 helper rules carry 'Source, not summary' and judging against the problem",
      "Source, not summary" in out and "exact" in out and "unfixed" in out, out)
check("42 brief template asks for the problem word for word and the customer-facing text",
      "Problem, word for word" in read(os.path.join(SKILL, "templates", "brief.md"))
      and "Customer-facing text" in read(os.path.join(SKILL, "templates", "brief.md")))
check("43 SKILL.md stays short (under 18.6 KB), and what a compaction brings back under 14.7 KB",
      os.path.getsize(os.path.join(SKILL, "SKILL.md")) < 18600
      and len(read(os.path.join(SKILL, "SKILL.md")).split("## Sub-sessions")[0].encode()) < 14700,
      os.path.getsize(os.path.join(SKILL, "SKILL.md")))

# 44 a top-level lead with a repo-local ledger: never helper rules
proj = os.path.join(home, "work", "shop")
os.makedirs(os.path.join(proj, "docs", "dev"))
os.makedirs(os.path.join(proj, ".claude"))
PLED = os.path.join(proj, "docs", "dev", "ledger.md")
long_first = "status line " * 250
open(PLED, "w").write(long_first + "\n\n# The Mail Shop\n\n## Asks\n- one [working]\n")
L_SID = "leadlead-1111-2222"
child = {"CLAUDE_CODE_CHILD_SESSION": "1"}
rc, out, err = run(HOOK, ["start"], stdin=json.dumps({"session_id": L_SID, "source": "startup", "cwd": proj}), extra=child)
check("44 unregistered session with docs/dev/ledger.md, no profile: silent", out == "", out[:200])
profile("Project ledger hint: yes\nHelper rules in all app sessions: yes\n")
for src in ("startup", "compact"):
    rc, out, err = run(HOOK, ["start"], stdin=json.dumps({"session_id": L_SID, "source": src, "cwd": proj}), extra=child)
    check(f"44 unregistered lead with docs/dev/ledger.md ({src}): one register line, no helper rules",
          "HELPER RULES" not in out and "ask them nothing" not in out and out.strip().startswith("If you are this project's orchestrator")
          and len(out) < 200, out[:200])
rc, out, err = run(HOOK, ["start"], stdin=json.dumps({"session_id": L_SID, "source": "startup", "cwd": os.path.join(home, "nowhere")}), extra=child)
check("44 unknown top-level session elsewhere: nothing at start", out == "", out[:120])
fresh("named-piece", ["zzzzzzzz-1111"], body="## Setup\n- Repo: " + os.path.join(home, "work", "other") + "\n")
rc, out, err = run(HOOK, ["start"], stdin=json.dumps({"session_id": L_SID, "source": "startup", "cwd": os.path.join(home, "work", "other")}), extra=child)
check("44 unknown session in a folder a ledger names: the register line", out.strip().startswith("If you are this project's orchestrator"), out[:120])
before = read(PLED)
open(PLED, "w").write("<!-- orchestrator-sessions: " + L_SID + " app_leadlead -->\n" + before)
open(os.path.join(proj, "docs", "dev", "sources.md"), "w").write("# Sources\n\n## Strip copy (15 Dec)\nUser: \"keep the gap line\"\n")
rc, out, err = run(HOOK, ["start"], stdin=json.dumps({"session_id": L_SID, "source": "compact", "cwd": proj}), extra=child)
check("44 registered repo-local ledger: ledger, compact note and sources.md beside it, no helper rules",
      out.startswith("ORCHESTRATOR LEDGER") and "JUST COMPACTED" in out and "# The Mail Shop" in out
      and "SOURCES (" in out and "keep the gap line" in out and "HELPER RULES" not in out and len(out) < 9900, out[:300])
check("44 nothing written in the repo", sorted(os.listdir(os.path.join(proj, "docs", "dev"))) == ["ledger.md", "sources.md"],
      os.listdir(os.path.join(proj, "docs", "dev")))
open(os.path.join(proj, ".claude", "settings.json"), "w").write(json.dumps({"hooks": {"SessionStart": [{"hooks": [
    {"type": "command", "command": "cat \"$CLAUDE_PROJECT_DIR/docs/dev/ledger.md\" 2>/dev/null || true"}]}]}}))
rc, out, err = run(HOOK, ["start"], stdin=json.dumps({"session_id": L_SID, "source": "compact", "cwd": proj}), extra=child)
check("44 the repo's own hook prints the ledger: plugin prints header and sources only",
      out.startswith("ORCHESTRATOR LEDGER") and "# The Mail Shop" not in out and "printed by the project's own start hook" in out
      and "keep the gap line" in out, out[:300])
rc, out, err = run(HOOK, ["precompact"], stdin=json.dumps({"session_id": L_SID, "cwd": proj}))
check("44 precompact knows the repo-local lead", "This session is an orchestrator" in out, out[:120])
rc, out, err = run(HOOK, ["prompt"], stdin=json.dumps({"session_id": L_SID, "prompt": "hi", "cwd": proj}), extra=child)
check("44 prompt hook writes nothing in the repo", plain(out).strip() == "" and "inbox.md" not in os.listdir(os.path.join(proj, "docs", "dev")), out[:120])
rc, out, err = run(HOOK, ["subagent"], stdin=json.dumps({"session_id": "sub-of-anyone", "agent_type": "runner"}), extra=child)
check("44 subagents still get the helper rules", "HELPER RULES" in out, out[:120])


# 45 stall watchdog (scripts/watchdog.py, run by a LaunchAgent every 10 min)
WD = os.path.join(SKILL, "scripts", "watchdog.py")
for n in os.listdir(ROOT):  # a clean orchestrator root: only the ledgers made here
    shutil.rmtree(os.path.join(ROOT, n), ignore_errors=True) if not n.startswith(".") or n == ".watchdog" else None
def wd(now_ts, dirs=""):
    return run(WD, [], extra={"ORCH_TEST_NOW": now_ts, "ORCH_WATCHDOG_NOTIFY": "print", "ORCH_WATCH_DIRS": dirs})
rc, o, e = wd(at(12, 0))
profile(None)
check("45 no ledgers: runs clean, notifies nothing", rc == 0 and "0 ledgers" in o and "NOTIFY" not in o, o + e)
WL, _ = fresh("wd-piece", ["wwwwwwww-1111"], body="## Asks\n\n## Sessions\n"
      "- builder (subagent) · free delivery · working · expect 21:48\n- [done one](#app_d) · working · expect 21:00 [done]\n"
      "- [later](#app_l) · working · expect 23:30\n\n## Needs you\n- Old pick · since 10 Dec 09:00\n- Fresh pick\n")
_t = read(WL).replace("# wd-piece\n", "# Mail Shop: orchestrator ledger\n")
open(WL, "w").write(_t)
WI = os.path.join(ROOT, "wd-piece", "inbox.md")
rc, o, e = wd(at(22, 13))
check("45 overdue helper: one quiet notification with ledger, helper and minutes late",
      rc == 0 and "NOTIFY | Orchestrator watchdog | Mail Shop: builder (subagent) 25 min late | sound=no" in o
      and o.count("min late") == 1, o + e)
check("45 overdue helper: a [watchdog] OVERDUE line in its inbox", os.path.exists(WI)
      and "[watchdog] | WATCHDOG (automatic, not the user) 22:13: OVERDUE builder (subagent) (expected 21:48), 25 min late" in iread(WI), iread(WI) if os.path.exists(WI) else "")
check("45 Needs you older than 2 h: one notification; a new item waits", "NOTIFY | Needs you for 2 h+ | Mail Shop: Old pick" in o
      and "Fresh pick" not in o, o)
rc, o, e = wd(at(22, 23))
check("45 next run: no repeat of either notification or the inbox line", rc == 0 and "NOTIFY" not in o
      and iread(WI).count("OVERDUE builder") == 1, o + iread(WI))
out = hook("prompt", {"session_id": "wwwwwwww-1111", "prompt": "hi"})[1]
check("45 the lead's next prompt prints the watchdog line once", out.startswith("WATCHDOG (automatic, not the user) 22:13: OVERDUE builder"), out)
out = hook("prompt", {"session_id": "wwwwwwww-1111", "prompt": "again"})[1]
check("45 ... and not again", "WATCHDOG" not in out, out)
rc, o, e = wd(str(float(at(0, 30)) + 86400))
check("45 Needs you item first seen 2 h+ ago: notified once", "Mail Shop: Fresh pick" in o, o)
check("45 midnight: expect 23:30 at 00:30 next day is 60 min late, with a sound",
      "Mail Shop: later 60 min late | sound=yes" in o and "builder" not in o, o)
shutil.rmtree(os.path.join(ROOT, "wd-piece"))
fresh("wd-night", ["wwwwwwww-2222"], body="## Sessions\n- night job · working · expect 23:50\n- early · working · expect 00:20\n")
rc, o, e = wd(at(0, 5))
check("45 midnight: at 00:05 expect 23:50 is 15 min late; expect 00:20 is not", "wd-night: night job 15 min late" in o
      and "early" not in o, o)
rc, o, e = wd(at(23, 55))
check("45 at 23:55 the same day: neither is late yet (23:50 + 10 not reached; 00:20 ahead)", "wd-night:" not in o, o)
shutil.rmtree(os.path.join(ROOT, "wd-night"))
# damaged ledgers: garbage bytes, an unreadable file, a bad time; the good ledger is still read
os.makedirs(os.path.join(ROOT, "wd-bad"), exist_ok=True)
open(os.path.join(ROOT, "wd-bad", "ledger.md"), "wb").write(b"\xff\xfe\x00## Sessions\n- x \x00 working expect 99:99\n\x80")
fresh("wd-locked", ["wwwwwwww-3333"], body="## Sessions\n- y · working · expect 01:00\n")
os.chmod(os.path.join(ROOT, "wd-locked", "ledger.md"), 0)
fresh("wd-good", ["wwwwwwww-4444"], body="## Sessions\n- runner · working · expect 09:00\n")
rc, o, e = wd(at(9, 30))
os.chmod(os.path.join(ROOT, "wd-locked", "ledger.md"), 0o600)
check("45 damaged ledgers: no crash, logged, the good ledger still alerts", rc == 0 and "wd-good: runner 30 min late" in o
      and ("errors:" in o or os.geteuid() == 0), o + e)
open(os.path.join(ROOT, ".watchdog", "state.json"), "w").write("{not json")
rc, o, e = wd(at(9, 40))
check("45 damaged state file: starts over without crashing", rc == 0 and "ledgers" in o, o + e)
# repo-local ledger: its watchdog line goes outside the repo; the repo-local lead's prompt prints it
repo = os.path.join(home, "work2", "shop")
os.makedirs(os.path.join(repo, "docs", "dev"))
RL = os.path.join(repo, "docs", "dev", "ledger.md")
open(RL, "w").write("<!-- orchestrator-sessions: rrrrrrrr-1111 -->\n# Shop\n\n## Sessions\n- builder · working · expect 10:00\n")
open(os.path.join(home, "work2", "unreg.md"), "w").write("x")
rc, o, e = wd(at(10, 20), dirs=os.path.join(home, "work2"))
check("45 registered repo-local ledger: notified", "Shop: builder 20 min late" in o, o + e)
check("45 repo-local: nothing written in the repo", os.listdir(os.path.join(repo, "docs", "dev")) == ["ledger.md"], os.listdir(os.path.join(repo, "docs", "dev")))
out = run(HOOK, ["prompt"], stdin=json.dumps({"session_id": "rrrrrrrr-1111", "prompt": "hi", "cwd": repo}))[1]
check("45 repo-local lead's prompt prints the watchdog line", out.startswith("WATCHDOG (automatic, not the user) 10:20: OVERDUE builder"), out)
check("45 repo-local: still nothing written in the repo", os.listdir(os.path.join(repo, "docs", "dev")) == ["ledger.md"])


# 46 hands-on calls by the lead itself
H_SID = "hhhhhhhh-1111-2222"
HL, HI = fresh("hands-piece", [H_SID])
def post(tool, inp=None, sid=H_SID, extra=None):
    payload = {"session_id": sid, "tool_name": tool, "tool_input": inp or {}, "hook_event_name": "PostToolUse"}
    payload.update(extra or {})
    rc, out, err = hook("posttool", payload)
    if not out.strip():
        return rc, ""
    j = json.loads(out)
    assert j["hookSpecificOutput"]["hookEventName"] == "PostToolUse"
    return rc, j["hookSpecificOutput"]["additionalContext"]
hook("prompt", {"session_id": H_SID, "prompt": "fix the heading"})
# first nudge at 5 (was 3), firm from 10 (was 5); screenshots are ordinary calls; Reads never count
WORK = [("Bash", {"command": "npm test"}), ("Edit", {"file_path": "/repo/app/page.tsx"}), ("Bash", {"command": "npm run build"}),
        ("Write", {"file_path": "/repo/a.ts"}), ("NotebookEdit", {"notebook_path": "/repo/n.ipynb"})]
def turn(calls):
    """A new prompt, then these calls: the reminder after each one."""
    hook("prompt", {"session_id": H_SID, "prompt": "next thing"})
    return [post(t_, i_)[1] for t_, i_ in calls]
r = turn(WORK * 2 + WORK[:1])
r5, r10 = r[4], r[9]
check("46 calls 1-4: no output", r[:4] == [""] * 4, r[:4])
check("46 the 5th hands-on call: finish if nearly done, otherwise showrunner:runner", "5 hands-on calls" in r5
      and "nearly done" in r5 and "showrunner:runner" in r5 and len(r5.encode()) <= 300, r5)
check("46 calls 6-9: quiet", r[5:9] == [""] * 4, r[5:9])
check("46 the 10th: the firm reminder; the 11th: quiet", "HANDS-ON #10" in r10 and r[10] == "" and len(r10.encode()) <= 300, r[9:])
r = turn(WORK * 5)
check("46 25 calls: a line at exactly 5, 10 and 20, each one short line", [i + 1 for i, x in enumerate(r) if x] == [5, 10, 20]
      and all("\n" not in x and len(x.encode()) <= 160 for x in r if x), r)
r = turn([WORK[0]] * 25)
r2 = turn([WORK[0]] * 5)
check("46 after a turn of 25, a new prompt starts again at 5", [i + 1 for i, x in enumerate(r2) if x] == [5] and "5 hands-on" in r2[4], r2)
r = turn([("Bash", {"command": "ls"})] * 5)
check("46 a new prompt starts the count again", r[:4] == [""] * 4 and "5 hands-on" in r[4], r)
SHOT = ("mcp__Claude_Browser__computer", {"action": "screenshot"})
SIM = ("mcp__Claude_Code_iOS_Simulator__control", {"action": "screenshot"})
PW = ("Bash", {"command": "npx playwright screenshot http://localhost:3000 a.png"})
r = turn([SHOT, SIM, PW, SHOT, SHOT])
check("46 real screenshots: no nudge from the 1st, each one ordinary call, so the usual nudge at the 5th",
      r[:4] == [""] * 4 and "5 hands-on calls" in r[4] and "screenshot" not in r[4].lower(), r)
r = turn([("Bash", {"command": c}) for c in ("grep -rn 'screenshot' src", "sed -n '/screenshot/p' a.md", "cat screenshot-notes.txt",
                                            "python3 -c 'print(\"playwright screenshot\")'", "echo screenshot")])
check("46 a command that only mentions 'screenshot' is not a shot: an ordinary call", r[:4] == [""] * 4
      and "screenshot" not in r[4].lower() and "5 hands-on calls" in r[4], r)
PIC = ("Read", {"file_path": "/repo/shot.png"})
r = turn([WORK[0], WORK[2], PIC, PIC])
check("46 2 Bash calls + 2 picture Reads: no reminder", r == [""] * 4, r)
r = turn(WORK[:4] + [PIC] * 8 + WORK[:1])
check("46 picture Reads never count, and no text comes right after one", r[:12] == [""] * 12 and "5 hands-on" in r[12], r)
r = turn(WORK * 2 + [PIC])
check("46 a picture Read past the 10th call: still no text", "HANDS-ON #10" in r[9] and r[10] == "", r[9:])
def bash(*cmds):
    return [("Bash", {"command": c}) for c in cmds]
CLICK = ("mcp__Claude_Browser__computer", {"action": "left_click"})
TAP = ("mcp__Claude_Code_iOS_Simulator__control", {"action": "tap"})
r = turn([CLICK] * 4 + WORK[:1] + WORK[1:2] * 5 + bash("cd /repo && npx vitest run a.test.ts", "CI=1 pytest -q | tail -5") * 4 + [CLICK] * 2)
check("46 each line names the calls since the last one, the biggest first",
      "the browser steps (4), test runs (1)." in r[4] and "the file edits (5)." in r[9] and "the test runs (8), browser steps (2)." in r[19], [r[4], r[9], r[19]])
for what, calls in (("app steps", [TAP] * 5), ("builds and checks", bash("npm run build", "npx tsc --noEmit", "pnpm lint", "make", "cargo build")),
                    ("test runs", bash("npm test", "npm run test:unit", "python3 tests/test_a.py", "TZ=UTC go test ./...", "npx playwright test")),
                    ("browser steps", bash("npx playwright screenshot http://localhost:3000 a.png") * 5),
                    ("file searches and reading", bash("grep -rn 'npm test' .", "cat pytest.ini", "ls", "D=/repo; sed -n 1,9p a.md", "cd /repo && find . -name '*.ts' | head")),
                    ("scripts", bash("python3 - <<'E'\nmake it\nE", "node a.js", "python3 b.py | tail -3", "bash c.sh", "python3 -c 'print(1); git x'")),
                    ("git steps", bash("git commit -m \"fix; pytest\"", "gh pr view 1", "cd /repo && git status", "git log | cat", "git diff")),
                    ("shell commands", bash("echo npm test", "mkdir x", "cp a b", "sleep 1", "ps aux"))):
    r = turn(calls)
    check(f"46 named as {what}", f"the {what} (5)." in r[4], r[4])
own = turn([("Edit", {"file_path": HL}), ("Bash", {"command": "python3 -I /x/scripts/ledger-hook.py late hands-piece --after 20"}),
            ("Read", {"file_path": "/repo/a.ts"}), ("Grep", {"pattern": "x"}), ("Agent", {"prompt": "x"})] + WORK[:4])
check("46 ledger edits, ledger-hook commands, text Reads, Grep and Agent don't count", own == [""] * 9, own)
hook("prompt", {"session_id": H_SID, "prompt": "q2"})
sub = [post("Bash", {"command": "npm test"}, extra={"agent_id": "agent-1"})[1] for _ in range(11)]
sub.append(post("mcp__Claude_Browser__computer", {"action": "screenshot"}, extra={"agent_id": "agent-1"})[1])
check("46 the lead's subagents: never counted, never reminded", sub == [""] * 12, sub)
other = [post("Bash", {"command": "npm test"}, sid="zzzzzzzz-not-a-lead")[1] for _ in range(11)]
other.append(post("mcp__Claude_Browser__computer", {"action": "screenshot"}, sid="zzzzzzzz-not-a-lead")[1])
check("46 a session that is not a registered lead: no output ever", other == [""] * 12, other)
rc, out, err = run(HOOK, ["posttool"], stdin=json.dumps({"session_id": H_SID, "tool_name": "Bash", "tool_input": {}}),
                   extra={"ORCH_TEST_FAIL": "posttool"})
check("46 an error inside posttool: exit 0, no output (never blocks)", rc == 0 and out == "", (rc, out))
rc, out, err = run(HOOK, ["posttool"], stdin="{broken")
check("46 broken input: exit 0, no output", rc == 0 and out == "", (rc, out))
check("46 nothing that blocks: no 'decision' or 'block' key in any reminder",
      all("block" not in json.dumps(x) for x in (r5, r10)), "")

# 46b the rules agree across files
docs = {f: read(os.path.join(PLUGIN if f.startswith("agents/") else SKILL, f)) for f in ("SKILL.md", "playbook.md", "agents/designer.md", "agents/runner.md", "templates/brief.md")}
check("46b no file still says options by default or that the lead skips the pictures",
      not re.search(r"3 real options|3 by default|never one,|won't open the rest|options by default", "\n".join(docs.values())), "")
check("46b the lead judges each named spot from the picture; briefs list the spots, reports map spot -> picture -> seen",
      "one line per spot" in docs["SKILL.md"] and "Spots named:" in docs["templates/brief.md"]
      and "`spot (width) -> /abs/after.png -> what is seen" in docs["agents/runner.md"], "")
check("46b 'Fits, no overflow' is not a pass: playbook and runner", all("Fits, no overflow" in docs[f] for f in ("playbook.md", "agents/runner.md")), "")

# 46c the user's questions: named once, on the first message of a new day, only when the lead tagged them
QS = "qqqqqqqq-1111-2222"
QL, _ = fresh("question-piece", [QS])
D46 = time.mktime((2026, 3, 10, 9, 0, 0, 0, 0, -1))
def day46(asks, day, prompt="go on"):
    text = f"<!-- orchestrator-sessions: {QS} -->\n# Question piece\n\n## Setup\n- Status: active · Pruned: 2026-03-09\n\n## Asks\n{asks}\n\n## Now\n"
    open(QL, "w").write(text)
    return run(HOOK, ["prompt"], stdin=json.dumps({"session_id": QS, "prompt": prompt}), extra={"ORCH_TEST_NOW": str(D46 + day * 86400)})[1]
Q1 = "- **Can guests pay later? (9 Mar):** [question] needs the bank's answer"
o = day46(Q1, 0)
check("46c a question still open on a new day: named once", "UNANSWERED: Can guests pay later? (9 Mar). Answer now" in o and o.count("UNANSWERED") == 1, o)
check("46c later the same day: silent", "UNANSWERED" not in day46(Q1, 0) and "UNANSWERED" not in day46(Q1 + "\n- **New (10 Mar):** [question] x", 0))
check("46c the next day: named again", "UNANSWERED" in day46(Q1, 1))
check("46c promised for a later day: silent until then", "UNANSWERED" not in day46(Q1.replace("[question]", "[question 2026-03-13]"), 2)
      and "UNANSWERED" in day46(Q1.replace("[question]", "[question 2026-03-13]"), 3))
o = day46("- **Is it live? (9 Mar):** [working] a question about the menu\n- **Old (9 Mar):** [question] [done] yes\n- [todo] what is the question?\n<!-- [question] = x -->\n  - [question] a note", 4)
check("46c no tag, answered, a comment or a sub-note: silent", "UNANSWERED" not in o and "New day" in o, o)
o = day46("\n".join(f"- **{'Long question ' * 8}{i}:** [question] x" for i in range(9)), 5, "status?")
check("46c many long ones: three and a count, the other lines uncut, all under 1 KB", "(+6 more)" in o and "STATUS ASK" in o and len(o.encode()) <= 1024, o)
lt46 = read(os.path.join(SKILL, "templates", "ledger.md"))
check("46c docs: the tag is in SKILL.md and the ledger template", all("[question YYYY-MM-DD]" in t for t in (docs["SKILL.md"], lt46)))
check("46c docs: one check round of 15 minutes, more only for payments, sign-in and customer data: lead and helper",
      all("one check round" in docs[f] or "one round, 15 minutes" in docs[f] for f in ("SKILL.md", "playbook.md", "agents/runner.md"))
      and all("15" in docs[f] and re.search(r"payments, sign-in (?:and|or) customer data", docs[f], re.I) for f in ("SKILL.md", "playbook.md", "agents/runner.md")))
check("46c docs: a fix's check makes the fault happen first; not reproduced is never a pass",
      "make the fault happen" in docs["SKILL.md"] and all("could not reproduce" in docs[f] for f in ("playbook.md", "agents/runner.md", "templates/brief.md")))

# 47 connector use log: switches are account-wide, so off only when no session used one in 2 h
CJ = os.path.join(ROOT, ".connectors.json")
hook("posttool", {"session_id": "pppppppp-plain", "tool_name": "mcp__x__y", "tool_input": {}})
check("47 no profile: connector use is not logged at all", not os.path.exists(CJ))
profile("- Track connectors: yes\n- Keep connectors on: Linear, Figma\n")
day0 = time.time()
def post_at(ts, payload):
    return run(HOOK, ["posttool"], stdin=json.dumps(payload), extra={"ORCH_TEST_NOW": str(ts)})
GR, MB, SL_ID, FC = "11aa22bb-gran", "22bb33cc-meta", "33cc44dd-slak", "44dd55ee-fire"
rc, out, err = post_at(day0, {"session_id": "pppppppp-plain", "tool_name": f"mcp__{GR}__search_meetings", "tool_input": {}})
cj = json.loads(read(CJ)) if os.path.exists(CJ) else {}
check("47 any session's mcp__ use is logged with time and session, with no output", out == "" and rc == 0
      and cj.get("uses", {}).get(GR, {}).get("s") == "pppppppp", (out, cj))
status = {"servers": [
    {"name": "Notion", "id": GR, "kind": "connector", "status": "connected"},
    {"name": "Metabase", "id": MB, "kind": "connector", "status": "connected"},
    {"name": "Claude in Chrome", "id": SL_ID, "kind": "connector", "status": "connected"},
    {"name": "Firecrawl", "id": FC, "kind": "connector", "status": "connected"},
    {"name": "Spotify", "id": "55ee66ff-spot", "kind": "connector", "status": "disabled"},
    {"name": "plugin:design:slack", "kind": "plugin", "status": "connected"},
    {"name": "claude-artifacts", "kind": "other", "status": "connected"}]}
post_at(day0, {"session_id": "pppppppp-plain", "tool_name": "mcp__ccd_connectors__session_connectors_status", "tool_input": {},
               "tool_response": [{"type": "text", "text": json.dumps(status)}]})
cj = json.loads(read(CJ))
check("47 a session_connectors_status result teaches which claude.ai connectors exist (connector rows only)",
      sorted(v["name"] for v in cj["known"].values()) == ["Claude in Chrome", "Firecrawl", "Metabase", "Notion", "Spotify"], cj.get("known"))
C_SID = "cccccccc-1111-2222"
fresh("conn-piece", [C_SID])
out = run(HOOK, ["start"], stdin=json.dumps({"session_id": C_SID, "source": "startup"}), extra={"ORCH_TEST_NOW": str(day0 + 3600)})[1]
check("47 under 2 h of log: no switch-off line", "switch off" not in out, out[:300])
post_at(day0 + 29 * 3600, {"session_id": "qqqqqqqq-other", "tool_name": f"mcp__{GR}__get_meetings", "tool_input": {}})
post_at(day0 + 29 * 3600, {"session_id": "qqqqqqqq-other", "tool_name": "mcp__ccd_connectors__set_session_connector_enabled",
                           "tool_input": {"connector": "Spotify", "enabled": True}})
outs = {}
for src in ("startup", "resume", "compact"):
    outs[src] = run(HOOK, ["start"], stdin=json.dumps({"session_id": C_SID, "source": src}),
                    extra={"ORCH_TEST_NOW": str(day0 + 30 * 3600)})[1]
line = next((l for l in outs["startup"].splitlines() if "switch off" in l), "")
check("47 after 2 h: one line naming on-but-unused connectors (Firecrawl, Metabase), account-wide, <= 250 bytes",
      "Firecrawl" in line and "Metabase" in line and "account-wide" in line and len(line.encode()) <= 250, line)
check("47 never listed: Claude in Chrome (core), Notion (used by another session 1 h ago), Spotify (just turned on), "
      "plugin and other servers", not any(w in line for w in ("Chrome", "Notion", "Spotify", "plugin", "artifacts")), line)
check("47 the line shows on startup, resume and compact", all("switch off" in o for o in outs.values()), "")
post_at(day0 + 30 * 3600, {"session_id": "qqqqqqqq-other", "tool_name": "mcp__ccd_connectors__set_session_connector_enabled",
                           "tool_input": {"connector": FC, "enabled": False}})
out = run(HOOK, ["start"], stdin=json.dumps({"session_id": C_SID, "source": "startup"}), extra={"ORCH_TEST_NOW": str(day0 + 31 * 3600)})[1]
line = next((l for l in out.splitlines() if "switch off" in l), "")
check("47 a connector already switched off (by id) drops off the line", "Firecrawl" not in line and "Metabase" in line, line)
out = run(HOOK, ["start"], stdin=json.dumps({"session_id": "zzzzzzzz-plain-session", "source": "startup"}),
          extra={"ORCH_TEST_NOW": str(day0 + 31 * 3600)})[1]
check("47 a session that is not a lead: no connector line", out == "", out[:200])
# many idle connectors: the line stays within 250 bytes
big = {"servers": [{"name": f"Connector number {i:02d}", "id": f"id-{i:02d}-xxxxxxxx", "kind": "connector", "status": "connected"}
                   for i in range(30)]}
post_at(day0, {"session_id": "pppppppp-plain", "tool_name": "mcp__ccd_connectors__session_connectors_status", "tool_input": {},
               "tool_response": json.dumps(big)})
out = run(HOOK, ["start"], stdin=json.dumps({"session_id": C_SID, "source": "startup"}), extra={"ORCH_TEST_NOW": str(day0 + 31 * 3600)})[1]
line = next((l for l in out.splitlines() if "switch off" in l), "")
check("47 30 idle connectors: the line stays <= 250 bytes and says how many more", len(line.encode()) <= 250 and "more" in line, line)
# 1.2.15 off by default: 2 h limit, an order, also on a prompt once per 2 h per session
H = 3600
def ask(ts, sid=C_SID, prompt="next", cwd=None):
    return run(HOOK, ["prompt"], stdin=json.dumps(dict({"session_id": sid, "prompt": prompt}, **({"cwd": cwd} if cwd else {}))),
               extra={"ORCH_TEST_NOW": str(ts)})[1]
def begin(ts, src="startup", sid=C_SID):
    return run(HOOK, ["start"], stdin=json.dumps({"session_id": sid, "source": src}), extra={"ORCH_TEST_NOW": str(ts)})[1]
def cline(o):
    return next((l for l in o.splitlines() if l.startswith("CONNECTORS: switch off now")), "")
def learn(ts, rows, sid="pppppppp-plain"):
    post_at(ts, {"session_id": sid, "tool_name": "mcp__ccd_connectors__session_connectors_status", "tool_input": {},
                 "tool_response": json.dumps({"servers": [{"name": n, "id": i, "kind": "connector", "status": st} for n, i, st in rows]})})
def switch(ts, name, on, sid="qqqqqqqq-other"):
    post_at(ts, {"session_id": sid, "tool_name": "mcp__ccd_connectors__set_session_connector_enabled",
                 "tool_input": {"connector": name, "enabled": on}})
def use(ts, server, sid):
    post_at(ts, {"session_id": sid, "tool_name": f"mcp__{server}__x", "tool_input": {}})
os.remove(CJ)
fresh("conn-piece", [C_SID])
C2 = "c2c2c2c2-1111-2222-3333-444444444444"
fresh("conn-piece-two", [C2])
begin(day0); ask(day0); ask(day0, C2)  # the ordinary first lines are out of the way
ON = [("Firecrawl", FC, "connected"), ("Metabase", MB, "connected"), ("Claude in Chrome", SL_ID, "connected"), ("Spotify", "spot-id", "disabled")]
use(day0, FC, "pppppppp-plain")
learn(day0, ON)
check("47b nothing idle yet (1 h 59): start and prompt say nothing", not cline(begin(day0 + 2 * H - 60)) and ask(day0 + 2 * H - 60) == "", ask(day0 + 2 * H - 60))
o = ask(day0 + 2 * H + 60)
check("47b idle past 2 h: the prompt orders the switch-off, names them, says account-wide and this computer",
      "Firecrawl" in cline(o) and "Metabase" in cline(o) and "account-wide" in cline(o) and "this computer" in cline(o)
      and "Chrome" not in o and "Spotify" not in o, o)
check("47b once per 2 h per session: silent on the next prompts, another session still gets it",
      ask(day0 + 2 * H + 120) == "" and ask(day0 + 4 * H) == "" and cline(ask(day0 + 2 * H + 120, C2)) != "")
check("47b still idle 2 h later: said again", cline(ask(day0 + 4 * H + 61)) != "")
check("47b start and compaction always show it, and the prompt after them stays silent",
      cline(begin(day0 + 7 * H)) and cline(begin(day0 + 7 * H + 60, "compact")) and ask(day0 + 7 * H + 120) == "")
# just switched on: by the tool (any case), or seen on in a status answer
switch(day0 + 9 * H, "spotify", True)
learn(day0 + 9 * H + 60, ON[:3] + [("Spotify", "spot-id", "connected"), ("Canva", "canva-id", "connected")])
o = cline(ask(day0 + 10 * H + 59 * 60))
check("47b just switched on (by the tool, or first seen on): not listed before its 2 h, others are",
      "Firecrawl" in o and "Spotify" not in o and "Canva" not in o, o)
learn(day0 + 10 * H, ON[:3] + [("Spotify", "spot-id", "connected"), ("Canva", "canva-id", "connected")])
o = cline(begin(day0 + 11 * H + 120))
check("47b after its own 2 h it is listed; a later status answer doesn't restart the clock", "Spotify" in o and "Canva" in o, o)
use(day0 + 11 * H + 180, "claude_ai_Canva", "tttttttt-terminal")
o = cline(begin(day0 + 11 * H + 240))
check("47b a terminal session's use (claude_ai_ name) counts", "Spotify" in o and "Canva" not in o, o)
for n in ("Firecrawl", "Metabase", "Spotify", "Canva"):
    switch(day0 + 12 * H, n, False)
check("47b all off: silent at start and on a prompt", not cline(begin(day0 + 20 * H)) and not cline(ask(day0 + 20 * H, C2)))
learn(day0 + 20 * H, [("Slack", "slack-id", "connected")])
o = cline(begin(day0 + 23 * H))
check("47b Slack is off until needed like the rest: listed once idle", "Slack" in o, o)
# may this one go off now? other sessions of the last 2 h, own use never hides theirs
now = time.time()
os.remove(CJ)
use(now - 3 * H, MB, C_SID)
learn(now - 3 * H, ON)
use(now - 1800, FC, "qqqqqqqq-other"); use(now - 60, FC, C_SID); use(now - 60, MB, C_SID); use(now - 60, "plugin_design_linear", C_SID)
def may(*a, sid=C_SID):
    return run(HOOK, ["connectors", *a], sid=sid)[1]
check("47c connectors X: another session used it 30 min ago, my own later use doesn't hide it: leave it on",
      "Leave it on" in may("firecrawl") and "30 min ago" in may("firecrawl"), may("firecrawl"))
check("47c connectors X: only my session used it: switch it off", "Switch it off" in may("Metabase"), may("Metabase"))
check("47c connectors X: off, core and unknown ones are said as such", "already off" in may("Spotify") and "stays on" in may("Claude in Chrome")
      and "session_connectors_status first" in may("Nope"), may("Nope"))
o = may()
check("47c connectors: last use of all, plugin and local servers too, and since when it logs",
      "Log since" in o and "this computer only" in o and "plugin_design_linear (plugin or local): last used" in o
      and "- Firecrawl (connector, on): last used" in o and "Spotify" not in o and "ccd_" not in o, o)
# the size limit: a full prompt output plus 30 idle connectors
os.remove(CJ)
learn(day0, [(f"Connector number {i:02d}", f"id-{i:02d}-xxxxxxxx", "connected") for i in range(30)])
LC = os.path.join(ROOT, "conn-piece", "ledger.md")
open(LC, "a").write("\n" + "".join(f"- **Long ask number {i} \u00e9\u00e9\u00e9\u00e9\u00e9\u00e9\u00e9\u00e9 with more words (22 Dec):** [todo] x\n" for i in range(12)))
open(LC, "a").write("\n## Sessions\n" + "".join(f"- helper {i} with a long name · working · expect 00:01\n" for i in range(9)))
o = ask(day0 + 30 * H, prompt="status?")
check("47b a full prompt output plus the connector line stays under 1 KB, the line whole",
      len(o.encode()) <= 1024 and len(o) > 400 and "more" in cline(o) and len(cline(o).encode()) <= 250, (len(o.encode()), o))
# a lead whose ledger lives in the project gets it too, and nothing is written there
LP, L2 = os.path.join(home, "work", "conn-local"), "l2l2l2l2-1111-2222-3333-444444444444"
os.makedirs(os.path.join(LP, "docs", "dev"))
open(os.path.join(LP, "docs", "dev", "ledger.md"), "w").write("<!-- orchestrator-sessions: " + L2 + " -->\n# Local\n\n## Asks\n")
o1, o2 = ask(day0 + 30 * H, L2, cwd=LP), ask(day0 + 30 * H + 60, L2, cwd=LP)
check("47b a project-ledger lead gets the line once too; nothing written in the project",
      cline(o1) and o2 == "" and os.listdir(os.path.join(LP, "docs", "dev")) == ["ledger.md"], (o1, o2))
check("47b a session that is not a lead gets nothing on a prompt", ask(day0 + 30 * H, "zzzzzzzz-plain-session") == "")
profile("- Track connectors: yes\n- Keep connectors on: Connector number 00, connector number 01\n")
o = cline(ask(day0 + 40 * H, C2))
check("47d Keep connectors on: never listed, and `connectors` says they stay on", "number 02" in o and "number 00" not in o and "number 01" not in o
      and "stays on" in may("Connector number 00"), o)
before = read(CJ)
for p_ in (None, "- Call me: Sam\n", "- Track connectors: no\n"):
    profile(p_)
    use(day0 + 50 * H, FC, C_SID)
    check(f"47d not opted in ({p_!r}): no line at start or on a prompt, nothing logged, `connectors` says ask first",
          not cline(begin(day0 + 50 * H)) and not cline(ask(day0 + 50 * H)) and "CONNECTORS" not in ask(day0 + 60 * H, C2) and read(CJ) == before
          and "only on a yes" in may("Firecrawl"), may("Firecrawl"))
profile("- Track connectors: yes\n- Keep connectors on: Linear, Figma\n")
# concurrent writers: 12 sessions at once, each a different server; no use lost, file stays valid JSON
os.remove(CJ)
procs = [subprocess.Popen([sys.executable, "-I", HOOK, "posttool"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          env={"HOME": home, "PATH": os.environ["PATH"], "TMPDIR": home, "ORCH_NO_DEDUPE": "1"}, text=True)
         for _ in range(12)]
for i, pr in enumerate(procs):
    pr.stdin.write(json.dumps({"session_id": f"s{i:02d}xxxxxxxx", "tool_name": f"mcp__srv{i:02d}__t", "tool_input": {}}))
    pr.stdin.close()
outs12 = [pr.stdout.read() for pr in procs]
[pr.wait() for pr in procs]
cj = json.loads(read(CJ))
check("47 12 sessions writing at once: all 12 uses kept, valid JSON, no output, no temp files left",
      len(cj["uses"]) == 12 and all(o == "" for o in outs12)
      and not [n for n in os.listdir(ROOT) if n.endswith(".tmp")], (len(cj.get("uses", {})), os.listdir(ROOT)))
open(CJ, "w").write("{garbage")
rc, out, err = post_at(day0, {"session_id": "pppppppp-plain", "tool_name": f"mcp__{GR}__x", "tool_input": {}})
check("47 a damaged log: starts over, exit 0, no output", rc == 0 and out == "" and GR in json.loads(read(CJ))["uses"], (rc, out))
check("47 playbook: off is the default, 2 h, the log's limit, plugin servers, hiding only on a yes; finished rows corrected",
      all(w in read(os.path.join(SKILL, "playbook.md")) for w in ("ff is the default", "last 2 h", "this computer only", "deniedMcpServers",
          "next new chat", "reread the finished rows")) and "24 h, switch off" not in read(HOOK))
os.environ.pop("ORCH_NO_DEDUPE", None)
t0 = time.time()
for _ in range(5):
    post_at(day0, {"session_id": "pppppppp-plain", "tool_name": f"mcp__{GR}__x", "tool_input": {}})
dt = (time.time() - t0) / 5
check("47 a logged mcp__ call costs under 150 ms", dt < 0.15, round(dt, 3))
check("47 SKILL.md: say so when turning a connector on; off only on a yes, or by itself when opted in",
      "turned on X (all sessions), usable next turn" in read(os.path.join(SKILL, "SKILL.md"))
      and "Turn one off only on a yes, or with `Track connectors: yes`" in read(os.path.join(SKILL, "SKILL.md")), "")
profile(None)

# 48 an older ledger with "Needs <name>" and "[needs <name>]" works as it is
for who in ("Sam", "Lee", "Ana Maria"):  # any name, one word or two
    slug, sid = "old-" + who.split()[0].lower(), "old00000-" + who[:2].lower()
    OL, OI = fresh(slug, [sid], body=f"## Asks\n- **Pick (12 Dec):** [needs {who}] a colour\n- **Bye (12 Dec):** [done] x\n\n## Needs {who}\n"
                   "- Old question · since 10 Dec 09:00\n\n## Sessions\n\n## Decisions\n- 12 Dec: blue\n")
    before = read(OL)
    rc, out, err = hook("start", {"session_id": sid, "source": "startup"})
    check(f"48 'Needs {who}' ledger: start prints it unchanged", f"## Needs {who}" in out and "Old question" in out and "since 10 Dec" in out and read(OL) == before, out[:200])
    rc, out, err = hook("prompt", {"session_id": sid, "prompt": "hello there"})
    check(f"48 'Needs {who}' ledger: prompt lists the open ask, saves the message, archives [done], keeps the heading",
          "Pick" in out and "hello there" in iread(OI) and f"## Needs {who}" in read(OL) and f"[needs {who}] a colour" in read(OL)
          and "**Bye" not in read(OL) and "**Bye" in read(os.path.join(ROOT, slug, "archive.md")), out)
    rc, o, e = wd(at(22, 13))
    check(f"48 'Needs {who}' ledger: the watchdog sees the waiting item", f"{slug}: Old question" in o, o + e)
    # too big for the start output: the needs section is one of those kept
    open(OL, "a").write("- " + "z" * 14000 + "\n")
    rc, out, err = hook("start", {"session_id": sid, "source": "compact"})
    check(f"48 'Needs {who}' ledger over the cap: its open decisions are still printed", "Old question" in out and "zzzz" not in out[:9000] and len(out) < 9900, (len(out), out[:300]))
    shutil.rmtree(os.path.join(ROOT, slug))
tpl = read(os.path.join(SKILL, "templates", "ledger.md"))
check("48 new ledgers say 'Needs you' and '[needs you]'", "\n## Needs you\n" in tpl and "[needs you]" in tpl)

# 49 the optional profile
PF = "prof0000-1111"
PFL, PFI = fresh("prof-piece", [PF])
rc, out, err = hook("start", {"session_id": PF, "source": "startup"})
check("49 no profile file: the ledger prints, nothing about a profile, no error", "# prof-piece" in out and "PROFILE" not in out and rc == 0 and err == "", out[:300] + err)
rc, out, err = hook("subagent", {"session_id": PF})
check("49 no profile file: helpers get the plain rules", "HELPER RULES" in out and "PROFILE" not in out, out[:200])
profile("<!-- hidden -->\n- Call me: Sam\n- Tone: ADHD mode\n\n## For helpers\n- Widest screen: 1920\n\n## Groups\n- shop: Shop\n")
rc, out, err = hook("start", {"session_id": PF, "source": "compact"})
check("49 the profile prints at start, without comments or the helpers' part",
      "PROFILE (~/.claude/orchestrators/profile.md)" in out and "Call me: Sam" in out and "shop: Shop" in out and "hidden" not in out and "1920" not in out, out)
rc, out, err = hook("subagent", {"session_id": PF})
check("49 '## For helpers' reaches the helpers, and only that", "Widest screen: 1920" in out and "Call me" not in out, out[-300:])
profile("".join(f"- rule {i} " + "p" * 80 + "\n" for i in range(200)))
open(PFL, "a").write("\n## Decisions\n" + "- d " * 8000 + "\n")
rc, out, err = hook("start", {"session_id": PF, "source": "compact"})
check("49 a huge profile and a huge ledger still fit the output limit", len(out) < 9900 and "rule 0" in out and "Read ~/.claude/orchestrators/profile.md for the rest" in out and "**One (13 Dec)" in out, len(out))
_t = read(PFL).split("\n## Decisions")[0]
open(PFL, "w").write(_t + "\n## Decisions\n" + "- d \n" * 1500)  # about 7.5 KB: fits only if the profile gives way
rc, out, err = hook("start", {"session_id": PF, "source": "compact"})
check("49 when space is short the profile is cut, not the ledger", out.count("- d ") == 1500 and "rule 0" in out and "for the rest" in out and len(out) <= 9500, (len(out), out.count("- d ")))
open(os.path.join(ROOT, "profile.md"), "wb").write(b"\xff\xfe\x00bad")
rc, out, err = hook("start", {"session_id": PF, "source": "startup"})
check("49 an unreadable profile never breaks the start output", rc == 0 and "prof-piece" in out, out[:200] + err)
profile(None)
rc, out, err = run(HOOK, ["init", "help-line", "Help"], "help0000-1111")
check("49 init names the helpers in full", f"`{NAME}:runner`" in out and f"`{NAME}:designer`" in out, out)

# 50 a session that is not an orchestrator: every hook silent, nothing written, whatever it does
def tree(folder):
    return sorted((os.path.relpath(os.path.join(d, f), folder), os.path.getmtime(os.path.join(d, f))) for d, _, fs in os.walk(folder) for f in fs)
stranger = {"session_id": "stranger-0000", "cwd": home, "prompt": "hello", "source": "startup", "agent_id": "a", "tool_name": "Bash",
            "tool_input": {"command": "ls"}, "transcript_path": os.path.join(home, "none.jsonl")}
HJ = json.load(open(HOOKS_JSON))["hooks"]
CMDS = {c.replace(" 2>/dev/null || true", "").split()[-1]: c for ev in HJ.values() for g in ev for c in [h["command"] for h in g["hooks"]]}
def shell(cmd, payload, env):
    base = {"PATH": os.environ["PATH"], "CLAUDE_PLUGIN_ROOT": PLUGIN, "TMPDIR": home, "ORCH_NO_DEDUPE": "1"}
    base.update(env)
    p = subprocess.run(["/bin/sh", "-c", CMDS[cmd]], input=json.dumps(payload), capture_output=True, text=True, env=base, cwd=payload.get("cwd") or home)
    return p.returncode, p.stdout, p.stderr
before = tree(ROOT)
for app in ({}, {"CLAUDE_CODE_CHILD_SESSION": "1", "CLAUDE_CODE_HOST_SESSION_ID": "app_stranger-1"}):
    got = {c: shell(c, dict(stranger, **x), dict(app, HOME=home)) for c in CMDS for x in
           ([{}] if c != "posttool" else [{"tool_name": "mcp__x__y"}])}
    check(f"50 not an orchestrator ({'app' if app else 'terminal'}): eight hooks, exit 0, no output, no error", len(got) == 8 and all(v == (0, "", "") for v in got.values()), got)
check("50 ... and nothing written in the orchestrators folder", tree(ROOT) == before)
for src in ("clear", "resume"):
    check(f"50 ... also silent on {src}", shell("start", dict(stranger, source=src), {"HOME": home}) == (0, "", ""))

# 51 a computer that never used it: empty HOME, no python3, odd folders
empty = os.path.join(home, "empty home")
os.makedirs(empty)
got = {c: shell(c, dict(stranger, cwd=empty), {"HOME": empty}) for c in CMDS}
check("51 empty HOME: eight hooks, exit 0, no output, no error, nothing created", all(v == (0, "", "") for v in got.values()) and os.listdir(empty) == [], (got, os.listdir(empty)))
nopy = os.path.join(home, "nopy")
os.makedirs(nopy)
for tool in ("dirname", "uname", "sh", "cat"):
    os.symlink(shutil.which(tool), os.path.join(nopy, tool))
got = {c: shell(c, dict(stranger, session_id=PF), {"HOME": home, "PATH": nopy}) for c in CMDS}
check("51 no python3 on the computer: silent, exit 0", all(v == (0, "", "") for v in got.values()), got)
got = shell("start", dict(stranger, session_id=PF), {"HOME": home})
check("51 the same command prints the ledger for a registered session", got[0] == 0 and "prof-piece" in got[1], got)
spaced = os.path.join(home, "plugin with space")
shutil.copytree(PLUGIN, spaced)
got = shell("start", dict(stranger, session_id=PF), {"HOME": home, "CLAUDE_PLUGIN_ROOT": spaced})
check("51 a plugin folder with a space in its path works", "prof-piece" in got[1], got)

# 52 renaming the plugin: helper names follow plugin.json; SKILL.md names them once
pj = os.path.join(spaced, ".claude-plugin", "plugin.json")
d = json.load(open(pj)); d["name"] = "renamed-one"; open(pj, "w").write(json.dumps(d))
got = shell("start", dict(stranger, session_id=PF), {"HOME": home, "CLAUDE_PLUGIN_ROOT": spaced})
check("52 the start hook prints the helpers under the new plugin name", "`renamed-one:runner`" in got[1], got[1][:300])
sk = read(os.path.join(SKILL, "SKILL.md"))
check("52 SKILL.md names each helper in full exactly once, under the plugin's name", sk.count(f"`{NAME}:runner`") == 1 and sk.count(f"`{NAME}:designer`") == 1)
mk = json.load(open(os.path.join(REPO, ".claude-plugin", "marketplace.json")))["plugins"][0]
check("52 marketplace.json: same name, right folder, no second version number", mk["name"] == NAME and "version" not in mk
      and os.path.isfile(os.path.join(REPO, mk["source"], ".claude-plugin", "plugin.json")), mk)

# 53 /clear and resume never attach the wrong session
AM = os.path.join(home, ".claude", "projects", "-proj-am")
os.makedirs(AM)
XL, _ = fresh("amb-piece", ["ambled00-1111"])
for n in ("ambled00-1111", "someone0-else", "ambnew00-1111"):
    open(os.path.join(AM, n + ".jsonl"), "w").write("{}\n")
rc, out, err = hook("start", {"session_id": "ambnew00-1111", "source": "clear", "transcript_path": os.path.join(AM, "ambnew00-1111.jsonl")})
check("53 terminal /clear with another recent session in the folder: not attached", out == "" and "ambnew00" not in read(XL), out[:200])
open(os.path.join(AM, "ambkid00-1111.jsonl"), "w").write(json.dumps({"sessionId": "ambkid00-1111", "message": {"content": "report to session ambled00-1111"}}) + "\n")
rc, out, err = hook("start", {"session_id": "ambkid00-1111", "source": "resume", "transcript_path": os.path.join(AM, "ambkid00-1111.jsonl")})
check("53 resume of a helper whose text mentions the lead's id: not attached", out == "" and "ambkid00" not in read(XL), out[:200])

# 54 no network, no background job, nothing outside the standard library
code = "".join(read(os.path.join(SKILL, "scripts", f)) for f in ("ledger-hook.py", "ctx.py", "watchdog.py"))
check("54 the scripts import no network module and never load a LaunchAgent",
      not re.search(r"^\s*(?:import|from)\s+(?:socket|urllib|http|ssl|ftplib|smtplib|requests|asyncio)\b|launchctl\s|\bcurl\b", code, re.M))

# 55 the What's running page: reminder, guard, Stop, all from the ledger's own line
import datetime
SLUG_A, SLUG_B = "aaaaaaaa-1111-4222-8333-444444444444", "bbbbbbbb-1111-4222-8333-444444444444"
URL_A, URL_B = "https://claude.ai/artifact/AAAApage", "https://claude.ai/artifact/BBBBpage"
def wbody(url, slug, extra=""):
    return ("## Setup\n- Status: active · Pruned: 2099-01-01\n" + (f"- What's running page: {url} · slug: {slug}\n" if slug else "")
            + "\n## Asks\n- **One (22 Dec):** [working] x\n\n## Now\nx\n" + extra)
WA, WB, WN = ("wwwwaaaa-1111-2222-3333-444444444444", "wwwwbbbb-1111-2222-3333-444444444444", "wwwwnone-1111-2222-3333-444444444444")
LA, _ = fresh("page-a", [WA], wbody(URL_A, SLUG_A))
LB, _ = fresh("page-b", [WB], wbody(URL_B, SLUG_B))
LN, _ = fresh("page-none", [WN], wbody("", ""))
GA, GB, GN = (os.path.join(os.path.dirname(l), ".page-guard.json") for l in (LA, LB, LN))
DBW = "mcp__claude-artifacts__db_write"
def iso(off=0):
    return datetime.datetime.fromtimestamp(time.time() + off, datetime.timezone.utc).astimezone().isoformat(timespec="seconds")
def dbw(paths, sid=WA, slug=SLUG_A, at=None, extra=None, as_text=False):
    # each row gets a state it never had, so every write of one counts
    ops = [{"op": "set", "path": p_, "data": ({"at": at or iso()} if p_.startswith("steps/") else {"text": "x", "state": f"s{time.time()}"})} for p_ in paths]
    return post(DBW, {"slug": slug, "ops": json.dumps(ops) if as_text else ops}, sid=sid, extra=extra)[1]
def wstop(sid=WA, active=False, extra=None):
    rc_, out_, err_ = hook("stop", dict({"session_id": sid, "stop_hook_active": active, "hook_event_name": "Stop"}, **(extra or {})))
    assert rc_ == 0, (rc_, err_)
    return out_.strip()
sent = []
r = dbw(["sessions/helper_x"]); sent.append(r)
check("55 right session: a row without its plan item warns at once, with this page's slug", "helper_x" in r and "no plan item" in r and SLUG_A in r, r)
r = wstop(); sent.append(r)
check("55 stop blocks once: decision block, names the row and the slug", json.loads(r or "{}").get("decision") == "block" and "helper_x" in r and SLUG_A in r, r)
check("55 then it lets go (stop_hook_active, and again without it)", wstop(active=True) == "" and wstop() == "")
dbw(["sessions/helper_x"])
check("55 stop_hook_active is respected even with a row waiting, and it resets", wstop(active=True) == "" and wstop() == "")
check("55 row and plan item in one call: no warning, no block", dbw(["sessions/helper_x", "plan/01"]) == "" and wstop() == "")
r1, r2 = dbw(["sessions/helper_x"]), dbw(["plan/01"])
check("55 the plan item right after the row: warned, then clear, no block", "no plan item" in r1 and r2 == "" and wstop() == "", (r1, r2))
check("55 plan item first, then the row: nothing", dbw(["plan/01"]) == "" and dbw(["sessions/helper_x"]) == "" and wstop() == "")
r = dbw(["sessions/helper_x"])
check("55 the next turn starts afresh", "no plan item" in r and '"block"' in wstop(), r)
check("55 ops sent as JSON text are read too", "helper_y" in dbw(["sessions/helper_y"], as_text=True) and '"block"' in wstop())
check("55 the page's link works in place of the slug", "no plan item" in dbw(["sessions/helper_x"], slug=URL_A) and '"block"' in wstop())
r = dbw(["steps/helper_x_01"], at=iso(-600)); sent.append(r)
check("55 a step time 10 min off: warns and shows the real time", "wrong" in r and iso()[-6:] in r and iso()[:15] in r and "date" in r, r)
check("55 a step time 10 min ahead, unreadable, or without a zone: warns", all("wrong" in dbw(["steps/helper_x_01"], at=a) for a in (iso(600), "11:05", iso()[:19])))
check("55 a step time 4 min off, or in UTC with Z: fine", dbw(["steps/helper_x_01"], at=iso(-240)) == ""
      and dbw(["steps/helper_x_01"], at=datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")) == "")
check("55 steps alone never block the stop", wstop() == "")
sub55 = {"agent_id": "agent-7"}
r = [dbw(["steps/helper_x_02"], extra=sub55), dbw(["sessions/helper_x"], extra=sub55), wstop()]
check("55 a helper's writes (same session_id, own agent_id): no row or plan warning, no block", r == [""] * 3, r)
check("55 a helper's wrong step time still warns", "wrong" in dbw(["steps/helper_x_02"], at=iso(-900), extra=sub55) and wstop() == "")
dbw(["sessions/helper_x"]); dbw(["plan/01"], extra=sub55)
check("55 a helper's plan write doesn't cover the lead's row", '"block"' in wstop())
check("55 other slug: nothing", dbw(["sessions/helper_x", "steps/a_1"], slug="cccccccc-1111-4222-8333-444444444444", at=iso(-900)) == "" and wstop() == "")
check("55 other session: nothing", dbw(["sessions/helper_x"], sid="wwwwzzzz-stranger") == "" and wstop(sid="wwwwzzzz-stranger") == ""
      and post("Agent", {"prompt": "x"}, sid="wwwwzzzz-stranger")[1] == "")
r = [dbw(["sessions/helper_x"], sid=WN), post("Agent", {"prompt": "x"}, sid=WN)[1], wstop(sid=WN)]
check("55 no page line: nothing, and no state file", r == [""] * 3 and not os.path.exists(GN), r)
LP, _ = fresh("page-placeholder", ["wwwwhold-1111"], read(os.path.join(SKILL, "templates", "ledger.md")).split("\n", 2)[2])
check("55 the template's placeholder line is no page", "What's running page:" in read(LP) and post("Agent", {"prompt": "x"}, sid="wwwwhold-1111")[1] == "")
LO, _ = fresh("page-elsewhere", ["wwwwelse-1111"], wbody("", "", f"\n## Next\n- What's running page: {URL_A} · slug: {SLUG_A}\n"))
check("55 a page line outside Setup doesn't count", dbw(["sessions/helper_x"], sid="wwwwelse-1111") == "")
ra, rb = post("Agent", {"prompt": "x"})[1], ""
ra, rb = post("Agent", {"prompt": "x"}, sid=WA)[1], post("mcp__ccd_session__start_session", {"prompt": "x"}, sid=WB)[1]
sent += [ra, rb]
check("55 the reminder after Agent and start_session names each lead's own slug", SLUG_A in ra and SLUG_B not in ra and SLUG_B in rb and SLUG_A not in rb
      and "steps/<job>_<nn>" in ra, (ra, rb))
check("55 a helper that starts a helper: no reminder", post("Agent", {"prompt": "x"}, sid=WA, extra=sub55)[1] == "")
dbw(["sessions/only_a"], sid=WA)
r = [dbw(["plan/01"], sid=WB, slug=SLUG_B), dbw(["sessions/only_a"], sid=WB, slug=SLUG_A), wstop(sid=WB)]
check("55 two ledgers never mix: B's plan write and B's write to A's page change nothing for A", r == [""] * 3 and "only_a" in wstop(sid=WA)
      and "only_a" not in read(GB), r)
ps = [subprocess.Popen([sys.executable, "-I", HOOK, "posttool"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                       env=dict(os.environ, HOME=home)) for _ in range(12)]
for i, p_ in enumerate(ps):
    p_.stdin.write(json.dumps({"session_id": (WA, WB)[i % 2], "tool_name": DBW, "tool_input": {
        "slug": (SLUG_A, SLUG_B)[i % 2], "ops": [{"op": "set", "path": f"sessions/{'ab'[i % 2]}{i}", "data": {}}]}}))
    p_.stdin.close()
for p_ in ps:
    p_.wait(); p_.stdout.close()
ga, gb = json.loads(read(GA))["rows"], json.loads(read(GB))["rows"]
check("55 twelve writes at once from two leads: each file holds its own six rows", len(ga) == 6 and len(gb) == 6
      and all(x[0] == "a" for x in ga) and all(x[0] == "b" for x in gb), (ga, gb))
r = [subprocess.Popen([sys.executable, "-I", HOOK, "stop"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=dict(os.environ, HOME=home)) for _ in range(2)]
for p_ in r:
    p_.stdin.write(json.dumps({"session_id": WA, "stop_hook_active": False})); p_.stdin.close()
r = [p_.stdout.read().strip() for p_ in r]
check("55 the Stop hook registered twice blocks once", sorted(bool(x) for x in r) == [False, True], r)
wstop(sid=WB)
big = wbody(URL_A, SLUG_A, "\n## Decisions\n" + "- 22 Dec: a long decision line to fill the ledger past one hook output\n" * 400)
open(LA, "w").write(read(LA).split("\n\n", 1)[0] + "\n\n" + big)
for src in ("compact", "resume", "startup"):
    out = hook("start", {"session_id": WA, "source": src})[1]
    check(f"55 {src} with a ledger too big to print: the page line is still there, once", out.count(SLUG_A) == 1 and URL_A in out and len(out) <= 9500, len(out))
check("55 after compaction the guard still reads the same slug", SLUG_A in post("Agent", {"prompt": "x"}, sid=WA)[1] and "no plan item" in dbw(["sessions/helper_x"]) and '"block"' in wstop())
tdir = os.path.join(home, "tr55"); os.makedirs(tdir)
open(os.path.join(tdir, WB + ".jsonl"), "w").write("{}\n")
NEWB = "wwwwbbb2-1111-2222-3333-444444444444"
open(os.path.join(tdir, NEWB + ".jsonl"), "w").write(json.dumps({"sessionId": WB}) + "\n")
out = hook("start", {"session_id": NEWB, "source": "resume", "transcript_path": os.path.join(tdir, NEWB + ".jsonl")})[1]
check("55 a resume under a new session_id finds the same page", SLUG_B in out and SLUG_B in post("Agent", {"prompt": "x"}, sid=NEWB)[1], out[:200])
r = dbw(["sessions/" + "very_long_row_name_" * 20 + str(i) for i in range(40)]); sent.append(r)
sent.append(wstop())
check("55 every page message stays under 1 KB", all(sent) and max(len(x.encode()) for x in sent) <= 1024, [len(x.encode()) for x in sent])
bad = [run(HOOK, ["stop"], stdin="{broken"), run(HOOK, ["posttool"], stdin=json.dumps({"session_id": WA, "tool_name": DBW, "tool_input": {"slug": SLUG_A, "ops": [1, None, {"path": 3}]}})),
       run(HOOK, ["posttool"], stdin=json.dumps({"session_id": WA, "tool_name": DBW, "tool_input": {"slug": SLUG_A, "ops": "{no"}}))]
open(GA, "w").write("garbage"); bad.append(run(HOOK, ["stop"], stdin=json.dumps({"session_id": WA})))
dbw(["sessions/helper_x"]); bad.append(run(HOOK, ["stop"], stdin=json.dumps({"session_id": WA}), extra={"ORCH_TEST_FAIL": "stop"}))
check("55 broken input, a broken state file or a crash: exit 0, no output", all(b[0] == 0 and b[1] == "" for b in bad), bad)
brief55, play55, skill55 = (read(os.path.join(SKILL, *f)) for f in (("templates", "brief.md"), ("playbook.md",), ("SKILL.md",)))
page55 = read(os.path.join(SKILL, "templates", "whats-running.html"))
check("55 brief.md carries the step rule above the 'stop here' line", all(w in brief55.split("stop here")[0] for w in ("Status page:", "every 15 minutes", "15 plain words", "`date`", "no paths")))
check("55 the page line, the publish steps and the 9 rules are in the docs", "- What's running page:" in skill55 and "declare_capabilities" in play55 and "The 9 rules" in play55)
check("55 the template: title, no fixed time zone, 15 s, Done today, no ids", all(w in page55 for w in ("<h1>What's running</h1>", "DateTimeFormat('en-GB', {hour", "POLL = 15000", "Done today ("))
      and "timeZone:" not in page55 and not re.search(r"[0-9a-f]{8}-[0-9a-f]{4}-|local_[0-9a-f]{8}", page55))

# 55 any time zone: the computer's own local time and offset, never a fixed one
def zoned(tz, at):
    return run(HOOK, ["posttool"], extra={"TZ": tz}, stdin=json.dumps({"session_id": WA, "tool_name": DBW, "tool_input": {
        "slug": SLUG_A, "ops": [{"op": "set", "path": "steps/helper_x_01", "data": {"at": at}}]}}))[1]
for tz in ("America/New_York", "Asia/Kolkata"):
    d_ = lambda off=0: subprocess.run([sys.executable, "-c", f"import time;print(time.strftime('%Y-%m-%dT%H:%M:%S%z', time.localtime(time.time()+{off})))"],
                                      env=dict(os.environ, TZ=tz), capture_output=True, text=True).stdout.strip()
    good, off10 = d_(), zoned(tz, d_(-600))
    offset = good[-5:-2] + ":" + good[-2:]
    check(f"55 TZ={tz}: `date +%z` output as it is, or with a colon in its offset: fine", zoned(tz, good) == "" and zoned(tz, good[:-5] + offset) == "", good)
    check(f"55 TZ={tz}: 10 min off warns with that zone's own time and offset", good[:15] in off10 and offset in off10 and "+04:00" not in off10, off10)
    check(f"55 TZ={tz}: a local time labelled as another zone warns", "wrong" in zoned(tz, good[:-5] + "+09:00"))
wstop()

# 55 no artifact tools: told once in a session that never writes to the page, then silent
WT = "wwwwterm-1111-2222-3333-444444444444"
fresh("page-term", [WT], wbody(URL_A, SLUG_A))
r = [post("Agent", {"prompt": "x"}, sid=WT)[1] for _ in range(3)]
check("55 a session that never writes to the page: one reminder, which says to skip it without db_write, then none", "skip" in r[0] and r[1:] == ["", ""] and wstop(sid=WT) == "", r)
dbw(["sessions/helper_x", "plan/01"], sid=WT); wstop(sid=WT)
check("55 once it has written, every new helper gets the reminder", all(SLUG_A in post("Agent", {"prompt": "x"}, sid=WT)[1] for _ in range(2)))
fresh("page-none-tools", ["wwwwnoto-1111"], wbody("", "").replace("## Setup\n", "## Setup\n- What's running page: none (no artifact tools here)\n"))
check("55 a ledger that says there is no page: nothing", post("Agent", {"prompt": "x"}, sid="wwwwnoto-1111")[1] == "" and wstop(sid="wwwwnoto-1111") == "")

# 55 the profile turns the page off, and back on
old55 = read(os.path.join(ROOT, "profile.md")) if os.path.exists(os.path.join(ROOT, "profile.md")) else None
for line in ("What's running page: off", "- What\u2019s running page: Off", "* what's running page: no"):
    profile("# Me\n\n" + line + "\n")
    r = [post("Agent", {"prompt": "x"}, sid=WB)[1], dbw(["sessions/helper_x", "steps/a_1"], sid=WB, slug=SLUG_B, at=iso(-900)), wstop(sid=WB)]
    check(f"55 profile {line!r}: no reminder, no warning, no block", r == [""] * 3, r)
check("55 page off: the start hook still prints the profile line, and adds no page line to a big ledger",
      "running page: no" in (o55 := hook("start", {"session_id": WA, "source": "compact"})[1]) and SLUG_A not in o55, o55[:300])
for line in ("What's running page: on", "<!-- What's running page: off -->", read(os.path.join(SKILL, "templates", "profile.md"))):
    profile(line + "\n")
    check(f"55 profile {line[:34]!r}...: the page stays on", "no plan item" in dbw(["sessions/helper_x"], sid=WB, slug=SLUG_B) and '"block"' in wstop(sid=WB))
profile(old55)
check("55 docs: the off line is in the profile template, playbook, SKILL.md and README; no-tools rule in both", all("What's running page: off" in t for t in (play55, skill55, read(os.path.join(REPO, "README.md"))))
      and "What's running page: on" in read(os.path.join(SKILL, "templates", "profile.md")) and "no artifact tools" in skill55 and "no artifact tools here" in play55)

check("56 22 Dec: the page shows by itself every time the skill is invoked (SKILL.md and playbook), with the link as the fallback",
      "mcp__ccd_view__show_pane" in skill55.split("## Sub-sessions")[0] and "Show the page" in play55 and 'pane: "artifact"' in play55
      and "is not an invocation" in play55 and "the link alone, first line" in play55)


# 57 two copies of the plugin loaded at once (two folders): every event that prints does so once
COPIES = [os.path.join(home, f"copy-{n}") for n in "ab"]
for c_ in COPIES:
    shutil.copytree(PLUGIN, c_)
def pair(cmd, payload, copies=2, fail=None):
    """The same event given to every copy at the same moment; the outputs that aren't empty."""
    ps = []
    for i in range(copies):
        e_ = {"HOME": home, "PATH": os.environ["PATH"], "TMPDIR": home, "ORCH_SIPS": fake}
        if fail == i:
            e_["ORCH_TEST_FAIL"] = cmd
        ps.append(subprocess.Popen([sys.executable, "-I", os.path.join(COPIES[i], "skills", "orchestrator", "scripts", "ledger-hook.py"), cmd],
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=e_, cwd=home))
    for p_ in ps:
        p_.stdin.write(json.dumps(payload)); p_.stdin.close()
    outs_ = [p_.stdout.read() for p_ in ps]
    for p_ in ps:
        p_.wait()
    return [o_ for o_ in outs_ if o_.strip()]
big57, unseen57 = png(os.path.join(home, "board-57.png"), 4220, 2736), png(os.path.join(home, "never-57.png"), 600, 400)
mk57d = os.path.join(home, f"orch-hook-{os.getuid()}")
WD = "wwwwdupe-1111-2222-3333-444444444444"
LD, _ = fresh("page-dupe", [WD], wbody(URL_A, SLUG_A))
def ev(tool, inp, tid, **kw):
    d = dict({"session_id": WD, "prompt_id": "turn-1", "tool_name": tool, "tool_input": inp}, **kw)
    return dict(d, tool_use_id=tid) if tid else d
ROW = {"slug": SLUG_A, "ops": [{"op": "set", "path": "sessions/h1", "data": {"text": "x"}}]}
pair("posttool", ev(DBW, dict(ROW, ops=ROW["ops"] + [{"op": "set", "path": "plan/01", "data": {}}]), "t-seed"))  # it writes, so reminders keep coming
r = [len(pair("posttool", ev("Agent", {"prompt": "same words"}, f"t-agent-{i}"))) for i in range(4)]
check("57 a helper started: one page reminder per tool call from two copies, and each of 4 identical-looking calls gets its own", r == [1] * 4, r)
pair("stop", {"session_id": WD, "prompt_id": "turn-1"})
r = [len(pair("posttool", ev(DBW, dict(ROW, ops=[{"op": "merge", "path": "sessions/h1", "data": {"state": f"s{i}"}}]), f"t-row-{i}"))) for i in range(3)]
check("57 a row without its plan item: one warning per write", r == [1] * 3, r)
r = [len(pair("posttool", ev(DBW, {"slug": SLUG_A, "ops": [{"op": "set", "path": "steps/a_1", "data": {"at": iso(-900)}}]}, "t-step", agent_id="ag1")))]
check("57 a helper's wrong step time: one warning", r == [1], r)
r = pair("stop", {"session_id": WD, "prompt_id": "turn-1"})
check("57 stop: two copies hold the turn once", len(r) == 1 and '"block"' in r[0], r)
r = pair("stop", {"session_id": WD, "prompt_id": "turn-1", "stop_hook_active": True})
check("57 stop right after: silent", r == [], r)
pair("prompt", {"session_id": WD, "prompt": "go", "prompt_id": "turn-2"})
r = [pair("posttool", ev("Bash", {"command": "npm test"}, f"t-bash-{i}", prompt_id="turn-2")) for i in range(10)]
check("57 two copies count a hands-on call once: reminded at the 5th and the 10th, once each",
      [len(x) for x in r] == [0, 0, 0, 0, 1, 0, 0, 0, 0, 1] and "5 hands-on" in r[4][0] and "#10" in r[9][0], [len(x) for x in r])
pair("prompt", {"session_id": WD, "prompt": "go", "prompt_id": "turn-3"})
r = [pair("posttool", ev("Bash", {"command": "npm test"}, f"t-one-{i}", prompt_id="turn-3"), copies=1) for i in range(5)]
check("57 one copy alone: counts as before", [len(x) for x in r] == [0, 0, 0, 0, 1], [len(x) for x in r])
pair("prompt", {"session_id": WD, "prompt": "go", "prompt_id": "turn-4"})
r = [pair("posttool", ev("Bash", {"command": "npm test"}, None, prompt_id="turn-4"), copies=1) for i in range(5)]
check("57 no tool_use_id in the input: identical calls still count one by one", [len(x) for x in r] == [0, 0, 0, 0, 1], [len(x) for x in r])
r = [len(pair("posttool", ev("Agent", {"prompt": "x"}, f"t-crash-{i}"), fail=i)) for i in range(2)]
check("57 one copy crashes: the other prints", r == [1, 1], r)
r = [pair("pretool", ev("Read", {"file_path": big57}, f"t-read-{i}")) for i in range(2)]
check("57 pretool, a big picture: one answer per Read, with the small copy", [len(x) for x in r] == [1, 1] and all(".previews" in x[0] for x in r), r)
r = pair("pretool", ev("SendUserFile", {"files": [unseen57]}, "t-send", transcript_path=tp))
check("57 pretool, a picture never opened: refused once", len(r) == 1 and '"deny"' in r[0], r)
r = [len(pair("subagent", {"session_id": WD, "prompt_id": "turn-4", "agent_id": f"ag-{i}", "agent_type": "x"})) for i in range(2)]
check("57 helper rules: once per helper, and every helper gets them", r == [1, 1], r)
r = [len(pair("start", {"session_id": WD, "source": s_})) for s_ in ("startup", "compact")] + [
     len(pair("precompact", {"session_id": WD, "trigger": "auto"}))]
check("57 start, compaction, precompact: once", r == [1, 1, 1], r)
repo57 = os.path.join(home, "repo57")
os.makedirs(os.path.join(repo57, "docs", "dev"))
open(os.path.join(repo57, "docs", "dev", "ledger.md"), "w").write("<!-- orchestrator-sessions: llllocal-57-1111 -->\n# Local\n\n## Setup\n- x\n")
CJ57 = read(CJ) if os.path.exists(CJ) else None
old57 = read(os.path.join(ROOT, "profile.md")) if os.path.exists(os.path.join(ROOT, "profile.md")) else None
profile("- Track connectors: yes\n")
json.dump({"since": 1, "uses": {}, "known": {"n-id": {"name": "Notion", "status": "connected"}}}, open(CJ, "w"))
r = []
for i in range(4):
    for f_ in (os.path.join(dp, n) for dp, _, ns in os.walk(ROOT) for n in ns if n == ".connectors-told"):
        os.remove(f_)
    r.append(len(pair("prompt", {"session_id": "llllocal-57-1111", "cwd": repo57, "prompt": "x", "prompt_id": f"loc-{i}"})))
check("57 a lead whose ledger lives in the project: its prompt lines come once too", r == [1] * 4, r)
mk57 = set(os.listdir(mk57d))
pair("posttool", {"session_id": "zzzzzzzz-stranger", "tool_name": "Bash", "tool_input": {"command": "ls"}, "tool_use_id": "z1"})
pair("posttool", ev("Read", {"file_path": "/x/a.txt"}, "t-plain"))
check("57 a stranger's call, or one that never earns a reminder: no marker written", set(os.listdir(mk57d)) == mk57, set(os.listdir(mk57d)) - mk57)

# 58 a connector switch applies at the end of the turn: an answer that still shows the old state doesn't undo it
def known(i):
    return json.loads(read(CJ))["known"].get(i, {})
def sw58(ts, name, on, sid="ssssssss-one", turn="A"):
    post_at(ts, {"session_id": sid, "prompt_id": turn, "tool_name": "mcp__ccd_connectors__set_session_connector_enabled",
                 "tool_input": {"connector": name, "enabled": on}})
def st58(ts, rows, sid="ssssssss-one", turn="A"):
    post_at(ts, {"session_id": sid, "prompt_id": turn, "tool_name": "mcp__ccd_connectors__session_connectors_status", "tool_input": {},
                 "tool_response": json.dumps({"servers": [{"name": n, "id": i, "kind": "connector", "status": s_} for n, i, s_ in rows]})})
def seed58(status):
    if os.path.exists(CJ):
        os.remove(CJ)
    st58(day0, [("Firecrawl", "f-id", status)], turn="0")
T8 = day0 + 5 * H
on58, off58 = [("Firecrawl", "f-id", "connected")], [("Firecrawl", "f-id", "disabled")]
seed58("connected"); sw58(T8, "Firecrawl", False); st58(T8 + 5, on58)
check("58 switched off, then a status in the same turn that still says connected: stays off", known("f-id").get("status") == "disabled", known("f-id"))
check("58 ... and it isn't ordered off a second time 2 h later", not cline(begin(T8 + 2 * H + 60)), begin(T8 + 2 * H + 60)[:300])
st58(T8 + 1500, on58)
check("58 ... still off after 25 min of the same turn", known("f-id").get("status") == "disabled", known("f-id"))
seed58("disabled"); sw58(T8, "Firecrawl", True); st58(T8 + 5, off58)
check("58 switched on, then a status that still says disabled: stays on, its 2 h still run from the switch",
      known("f-id").get("status") == "connected" and known("f-id").get("on_at") == T8, known("f-id"))
seed58("connected"); sw58(T8, "f-id", False); st58(T8 + 30, on58, sid="tttttttt-two", turn="Z")
check("58 another session's old answer 30 s later doesn't undo it either", known("f-id").get("status") == "disabled", known("f-id"))
st58(T8 + 20 * 60, on58, sid="tttttttt-two", turn="Z")
check("58 ... but its answer 20 min later is a real change: on again, with a fresh 2 h", known("f-id").get("status") == "connected" and known("f-id").get("on_at") == T8 + 20 * 60, known("f-id"))
seed58("connected"); sw58(T8, "Firecrawl", False); st58(T8 + 5, on58); st58(T8 + 60, on58, turn="B")
check("58 the next turn of the same session tells the truth: switched on again in the app gets through at once", known("f-id").get("status") == "connected", known("f-id"))
st58(T8 + 90, on58, sid="tttttttt-two", turn="Z")
check("58 ... and the old switch is forgotten after that", known("f-id").get("status") == "connected", known("f-id"))
seed58("disabled"); sw58(T8, "Firecrawl", True); st58(T8 + 60, off58, turn="B")
check("58 the same the other way: switched off in the app gets through on the next turn", known("f-id").get("status") == "disabled", known("f-id"))
seed58("connected"); sw58(T8, "Firecrawl", False); sw58(T8 + 10, "Firecrawl", True); st58(T8 + 20, off58)
check("58 two switches in one turn: the last one wins", known("f-id").get("status") == "connected", known("f-id"))
seed58("disabled"); sw58(T8, "Firecrawl", True); st58(T8 + 5, [("Firecrawl", "f-id", "needs-auth")])
check("58 switched on, and the answer says it needs a sign-in: that is kept, it isn't the old state", known("f-id").get("status") == "needs-auth", known("f-id"))
profile(old57)
if CJ57 is None:
    os.remove(CJ)
else:
    open(CJ, "w").write(CJ57)

# 59, 60 hand-over files the new session; the merge ask carries the key pictures
play59 = read(os.path.join(SKILL, "playbook.md"))
hand59 = play59.split("## Hand-over")[1].split("\n## ")[0]
check("59 hand-over: the new session goes into its sidebar group, only when the profile lists groups",
      "move_sessions" in hand59 and "If the profile lists sidebar groups" in hand59, hand59)
tpl59 = next(l for l in read(os.path.join(SKILL, "templates", "ledger.md")).splitlines() if l.startswith("- Project folder:"))
check("59 the ledger template has an optional Sidebar field", "Sidebar group:" in tpl59 and "only if" in tpl59, tpl59)
check("60 the merge ask carries the checker's 1-2 pictures", any("merge ask carries" in l and "1-2" in l
      for l in play59.split("## Checking a build")[1].split("\n## ")[0].splitlines()))

# 61 what counts as asking for the status, and what doesn't
WS = "wwwwstat-1111"
fresh("status-words", [WS])
def is_status(words):
    return hook("prompt", {"session_id": WS, "prompt": words})[1].startswith("STATUS ASK")
yes = ["status?", "how long", "What did you build so far?", "what have you built", "Make it fast", "ok, make it fast please!", "I need it in the next minute",
       "will this be ready in the next few minutes?", "it's been 45 min", "Its been over 45 minutes", "you said 45 min"]
no = ["make it fast on mobile", "The page is slow. Make it faster", "make it fast to load and keep the photos", "add a 45 min timer", "cook for 45 min, then rest it",
      "delivery takes 45 minutes, say so on the page", "show the bus that leaves in the next minute", "build the header", "make the card smaller"]
r = [w for w in yes if not is_status(w)]
check("61 asking where things stand gets the status line", r == [], r)
r = [w for w in no if is_status(w)]
check("61 an ordinary request doesn't", r == [], r)

# 62 one version everywhere
ver = json.load(open(os.path.join(PLUGIN, ".claude-plugin", "plugin.json")))["version"]
if os.path.exists(os.path.join(REPO, "CHANGELOG.md")):
    top = re.search(r"^## (\S+)", read(os.path.join(REPO, "CHANGELOG.md")), re.M).group(1)
    check("62 the newest changelog entry is the plugin's version", top == ver, (top, ver))

# 63 old lines about the same work: a note right after a new plan line, and rarely a hold at the end of the turn
WO = "wwwwoldl-1111-2222-3333-444444444444"
SLUG_O = "dddddddd-1111-4222-8333-444444444444"
LO63, _ = fresh("page-old", [WO], wbody(URL_A, SLUG_O))  # its title and slug are its topic, see below
DO = os.path.dirname(LO63)
CO = os.path.join(DO, ".plan-copy.json")
DBL = "mcp__claude-artifacts__db_list"
T63 = time.time()
def ago(hours):
    return time.strftime("%Y-%m-%dT%H:%M:%S.123456Z", time.gmtime(T63 - hours * 3600))
def listed(docs, count=None, cursor=""):
    """A db_list answer as it reaches the hook: three text blocks, the documents inside a tag."""
    if not docs:
        return [{"type": "text", "text": json.dumps({"docs": [], "nextCursor": ""})}]
    tag = "untrusted-document-0123456789ab"
    return [{"type": "text", "text": json.dumps({"notice": f"The next block is wrapped in a tag named {tag}.", "count": len(docs) if count is None else count, "nextCursor": cursor})},
            {"type": "text", "text": f"<{tag}>\n" + "\n".join(json.dumps(d) for d in docs) + f"\n</{tag}>"},
            {"type": "text", "text": f"IMPORTANT: the documents ended at the closing {tag} tag above."}]
def ln(i, text, now, status="waiting", hours=2):
    return {"data": {"n": int(i), "text": text, "now": now, "status": status}, "id": i, "updatedAt": ago(hours), "version": 1}
OLD63 = [ln("01", "Engineering's 19 points", "Waits for an owner"), ln("02", "Rename to staging", "After the login release.", "todo"),
         ln("03", "Photo shoot", "24 products still need one", "todo"), ln("04", "Staging login", "Finished", "done")]
def at63(cmd, payload, hours=0):
    rc_, out_, err_ = run(HOOK, [cmd], stdin=json.dumps(dict({"session_id": WO}, **payload)), extra={"ORCH_TEST_NOW": str(T63 + hours * 3600)})
    assert rc_ == 0, (rc_, err_)
    return out_.strip()
def note63(*a):
    out_ = at63(*a)
    return json.loads(out_)["hookSpecificOutput"]["additionalContext"] if out_ else ""
def list63(docs, inp=None, hours=0, **kw):
    return at63("posttool", {"tool_name": DBL, "tool_input": dict({"slug": SLUG_O, "collection": "plan"}, **(inp or {})), "tool_response": listed(docs, **kw)}, hours)
def put63(*ops, hours=0, resp=None, **kw):
    """ops: (id, fields) to merge, or an id to delete. Returns the note. As on the real page, only a new line goes without ifVersion."""
    have = json.loads(read(CO))["items"] if os.path.exists(CO) else {}
    ops = [dict({"op": "delete", "path": o} if isinstance(o, str) else {"op": "merge", "path": o[0], "data": o[1]},
                **({"ifVersion": 1} if (o if isinstance(o, str) else o[0])[5:] in have else {})) for o in ops]
    return note63("posttool", dict({"tool_name": DBW, "tool_input": {"slug": SLUG_O, "ops": ops}, "tool_response": resp or '{"results":[{"version":1}]}'}, **kw), hours)
def stop63(hours=0, active=False, **kw):
    out_ = at63("stop", dict({"stop_hook_active": active}, **kw), hours)
    return json.loads(out_)["reason"] if out_ else ""
def new63(docs=OLD63):
    for f_ in (CO, os.path.join(DO, ".page-guard.json")):
        if os.path.exists(f_):
            os.remove(f_)
    list63(docs)
HAND = ("plan/05", {"text": "Handover to Sam", "now": "Sam takes the engineering list over", "status": "working"})
STAG = ("plan/06", {"text": "Test site: staging address", "now": "Moving it to its own address", "status": "working"})
new63(); n = put63(HAND, STAG); r = stop63()
check("63 two new lines beside two old ones: the note names both old ones at once, with every other open line, not the done or the new ones",
      'plan/01 "Engineering\'s 19 points"' in n and 'plan/02 "Rename to staging"' in n and n.index("plan/03") > max(n.index("plan/01"), n.index("plan/02"))
      and not re.search(r"plan/0[456]", n) and "update, fold or delete" in n and len(n.encode()) <= 700, n)
print("      the note: " + n)
check("63 ... and the turn is held when both are still there at its end; the unrelated one isn't named",
      "plan/01" in r and "plan/02" in r and "plan/03" not in r and all(w in r for w in ("update it", "fold it", "delete it", "leave it alone")) and len(r.encode()) <= 700, r)
print("      the hold: " + r)
check("63 the second stop is quiet, flagged or not", stop63(active=True) == "" and stop63() == "")
r = [put63(("plan/05", {"now": "Sam has read the engineering list"})), stop63(), put63(("plan/05", {"status": "waiting"}), hours=30), stop63(hours=30)]
check("63 a new 'now' or status: no note and no hold, a day later neither", r == [""] * 4, r)
r = [put63(("plan/05", {"text": "Handover to Sam and Kim"})), stop63()]
check("63 a new title: a note, but a pair that a hold has named is never held again", "plan/01" in r[0] and r[1] == "", r)
r = [put63(("plan/07", {"text": "Engineering lunch", "now": "Booking", "status": "working"})), stop63()]
check("63 another new line about it: a new pair, held", "plan/01" in r[1] and "plan/02" not in r[1], r)
new63(); put63(HAND, STAG, ("plan/01", {"now": "Goes to Sam"}), "plan/02")
check("63 old lines updated or deleted in the same turn: quiet", stop63() == "")
new63(); put63(HAND, STAG); put63("plan/01"); put63(("plan/02", {"status": "done"}))
check("63 ... also in a later call of that turn", stop63() == "")
new63(); put63(HAND); put63("plan/05")
check("63 the new line itself deleted again: quiet", stop63() == "")
new63(); put63(HAND, STAG); r = stop63(active=True)
check("63 a turn already held once is never held again", r == "" and stop63() == "", r)
new63(); at63("posttool", {"tool_name": DBW, "tool_input": {"slug": SLUG_O, "ops": [{"op": "set", "path": "steps/a_01", "data": {"at": iso()}}]}})
check("63 a turn that wrote no plan line: quiet", stop63() == "")
new63(); r = [put63(("plan/05", {"text": "Gift cards", "now": "Drawing the back", "status": "working"})), stop63()]
check("63 nothing related: the note, no hold", "plan/01" in r[0] and r[1] == "", r)
new63(); r = [put63(("plan/05", {"text": "Gift cards", "now": "Sent to engineering for a look", "status": "working"}), ("plan/03", {"now": "x"})), stop63()]
check("63 a word in one of the two titles is enough", "plan/01" in r[1], r)
new63([ln("01", "Gift cards", "Waits for the printer")]); r = [put63(("plan/05", {"text": "Photo shoot", "now": "Printer sample next to it", "status": "working"})), stop63()]
check("63 ... a word in neither title isn't", "plan/01" in r[0] and r[1] == "", r)
new63([]); r = [put63(HAND), stop63()]
check("63 no other open line: nothing", r == ["", ""], r)
new63(); os.remove(CO); r = at63("posttool", {"tool_name": DBW, "tool_input": {"slug": SLUG_O, "ops": [
    {"op": "merge", "path": "plan/01", "ifVersion": 3, "data": {"text": "Engineering's 19 points", "status": "waiting"}},
    {"op": "merge", "path": "plan/02", "ifVersion": 3, "data": {"text": "Rename to staging", "status": "todo"}}]}})
check("63 lines that were there already but not in the copy (ifVersion) are not new", r == "" and stop63() == "", r)
new63(); put63(("plan/02", {"status": {"__delete__": True}}), STAG)
check("63 a field removed with __delete__ is gone from the copy", "status" not in json.loads(read(CO))["items"]["02"])
new63(); r = put63(HAND, resp='Error: {"error":{"code":"version_mismatch","message":"nothing was written"}}')
check("63 a refused write: no note, and nothing in the copy", r == "" and "05" not in json.loads(read(CO))["items"], r)
new63(); r = [put63(HAND, agent_id="ag-1"), stop63(agent_id="ag-1"), stop63()]
check("63 a helper's new line: no note, no hold", r == [""] * 3, r)

# 63 how old a line is: only in the note, only when the page says so
nodate = {k: v for k, v in ln("03", "Loyalty stamps", "Later").items() if k != "updatedAt"}
new63([ln("01", "Gift cards", "Printer has them", hours=50), ln("02", "Photo shoot", "Friday", hours=3), nodate])
r = [put63(HAND), stop63()]
check("63 the note gives the age from a day on, the oldest first; age alone never holds",
      'plan/01 "Gift cards" (2 days old); plan/02 "Photo shoot"; plan/03 "Loyalty stamps".' in r[0] and r[1] == "", r)

# 63 what a read does to the copy
def ids63():
    return sorted(json.loads(read(CO))["items"])
new63(); list63(OLD63[:1]); r = [ids63()]
list63(OLD63[1:2], cursor="more"); r.append(ids63())
list63(OLD63[2:3], inp={"cursor": "more"}); r.append(ids63())
at63("posttool", {"tool_name": DBL, "tool_input": {"slug": SLUG_O, "collection": "plan", "as_file": True}, "tool_response": [{"type": "text", "text": '{"count":4,"file":"/x"}'}]}); r.append(ids63())
at63("posttool", {"tool_name": DBL, "tool_input": {"slug": SLUG_O, "collection": "steps"}, "tool_response": listed([])}); r.append(ids63())
list63([]); r.append(ids63())
check("63 a full list replaces the copy, a page of one adds to it, a file or another collection changes nothing, an empty plan empties it",
      r == [["01"], ["01", "02"], ["01", "02", "03"], ["01", "02", "03"], ["01", "02", "03"], []], r)
get63 = listed([OLD63[0]["data"]]); get63[0]["text"] = json.dumps({"notice": "x", "count": 1, "exists": True, "updatedAt": ago(30), "version": 2})
at63("posttool", {"tool_name": "mcp__claude-artifacts__db_get", "tool_input": {"slug": SLUG_O, "path": "plan/01"}, "tool_response": get63}); r = json.loads(read(CO))["items"]
check("63 one line read with db_get goes in with its real age", list(r) == ["01"] and r["01"]["text"].startswith("Engineering") and 29 < (T63 - r["01"]["at"]) / 3600 < 31, r)
new63(); at63("posttool", {"tool_name": "mcp__claude-artifacts__db_str_replace", "tool_input": {"slug": SLUG_O, "path": "plan/02", "field": "now", "old_str": "login", "new_str": "engineering"}})
check("63 an edit inside a field reaches the copy", json.loads(read(CO))["items"]["02"]["now"] == "After the engineering release." and stop63() == "")
n = note63("posttool", {"tool_name": "mcp__claude-artifacts__db_str_replace", "tool_input": {"slug": SLUG_O, "path": "plan/02", "field": "text", "old_str": "staging", "new_str": "engineering"}})
r = stop63(); check("63 ... in the title it counts as a new one", "plan/01" in n and "plan/01" in r and "plan/02" not in n + r, (n, r))

# 63 words: the usual ones and the topic tell nothing, other alphabets work; long plans stay under 700 bytes
def line63(text):
    return ("plan/20", {"text": text, "now": "Drawing", "status": "working"})
new63([ln(f"{i:02}", f"Payment {w}", "x", "todo") for i, w in enumerate("cards refunds taxes emails banks tokens limits".split())])
r = [put63(line63("Payment colours")), stop63()]
check("63 a word that is in most open lines holds nothing", "plan/00" in r[0] and r[1] == "", r)
new63([ln("01", "Payment cards", "x"), ln("02", "Payment refunds", "x"), ln("03", "Photo shoot", "x")]); put63(line63("Payment colours")); r = stop63()
check("63 ... on a small plan too (3 of 4 lines)", r == "", r)
new63([ln("01", "Payment cards", "x"), ln("02", "Photo shoot", "x")]); put63(line63("Payment colours")); r = stop63()
check("63 ... but 2 of 3 is a match", "plan/01" in r, r)
t63 = read(LO63)
open(LO63, "w").write(re.sub(r"^# .*", "# Payments", t63, count=1, flags=re.M))
new63([ln("01", "Payment cards", "x"), ln("02", "Old page", "x"), ln("03", "Photo shoot", "x")]); r = [put63(line63("Payment for the old page")), stop63()]
check("63 the words of the orchestrator's own title and slug (page-old) hold nothing", "# Payments" in read(LO63) and "plan/01" in r[0] and r[1] == "", r)
open(LO63, "w").write(t63)
new63([ln("01", "Überweisung prüfen", "Bank"), ln("02", "\u0422\u0435\u0441\u0442\u043e\u0432\u044b\u0439 \u0441\u0435\u0440\u0432\u0435\u0440", "x"), ln("03", "\u0641\u0627\u062a\u0648\u0631\u0629", "x")])
put63(("plan/05", {"text": "ÜBERWEISUNG neu", "now": "x", "status": "working"}), ("plan/06", {"text": "\u0441\u0435\u0440\u0432\u0435\u0440 \u0641\u0627\u062a\u0648\u0631\u0629", "now": "x", "status": "working"})); r = stop63()
check("63 German, Russian and Arabic words match", all(f"plan/0{i}" in r for i in (1, 2, 3)), r)
for long_ in ("", " with a long title" * 5):
    new63([ln(f"{i:02}", f"Gift {i}{long_}", "x", hours=60) for i in range(1, 21)]); n = put63(("plan/30", HAND[1]))
    check("63 twenty open lines: at most 12 titles, the rest counted, under 700 bytes" + (", long titles" if long_ else ""),
          6 <= n.count("plan/") <= 12 and f"+{20 - n.count('plan/')} more" in n and len(n.encode()) <= 700, (len(n.encode()), n))
n = put63(("plan/31", {"text": "Bows", "status": "todo"}), ("steps/a_01", {"at": iso(-900)}))
check("63 with a wrong step time in the same call: both, still under 700 bytes", "wrong" in n and "New plan line" in n and len(n.encode()) <= 700, n)

# 63 the row check beside it
new63()
r = at63("posttool", {"tool_name": DBW, "tool_input": {"slug": SLUG_O, "ops": [{"op": "set", "path": "sessions/helper_sam", "data": {"name": "Engineering list", "doing": "Reading"}}]}})
raw = at63("stop", {"stop_hook_active": False})
check("63 a row without its plan item: the row message alone, as before", "no plan item" in r and "helper_sam" in raw and "no plan item" in raw and "plan/01" not in raw and stop63() == "", raw)
new63(); at63("posttool", {"tool_name": DBW, "tool_input": {"slug": SLUG_O, "ops": [{"op": "set", "path": "sessions/helper_sam", "data": {}}]}}); put63(HAND)
raw = at63("stop", {"stop_hook_active": False})
check("63 a row, then its new plan item beside an old one: one hold, for the old line", len(raw.splitlines()) == 1 and "plan/01" in raw and "helper_sam" not in raw and stop63() == "", raw)
new63(); put63(HAND)
ps = [subprocess.Popen([sys.executable, "-I", HOOK, "stop"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=dict(os.environ, HOME=home)) for _ in range(2)]
for p_ in ps:
    p_.stdin.write(json.dumps({"session_id": WO, "stop_hook_active": False})); p_.stdin.close()
r = [bool(p_.stdout.read().strip()) for p_ in ps]
check("63 the Stop hook registered twice holds once", sorted(r) == [False, True], r)

# 63 a broken or missing copy
for bad63 in ("garbage", "[]", '{"slug": "%s", "items": {"01": 5}, "held": 3}' % SLUG_O, '{"slug": "%s", "items": {"01": {"text": 4, "at": "x", "status": []}}, "held": [1]}' % SLUG_O, None):
    new63(); put63(HAND)
    if bad63 is None:
        os.remove(CO)
    else:
        open(CO, "w").write(bad63)
    b = run(HOOK, ["stop"], stdin=json.dumps({"session_id": WO}))
    check(f"63 copy file {str(bad63)[:20]!r}: silent", b == (0, "", ""), b)
at63("posttool", {"tool_name": DBW, "tool_input": {"slug": SLUG_O, "ops": [{"op": "set", "path": "sessions/helper_z", "data": {}}]}}); open(CO, "w").write("garbage")
check("63 ... and the row check still works beside it", "helper_z" in stop63())
check("63 docs: the rule is in the playbook and SKILL.md", "Old lines first" in play55 and "read every open line first" in skill55)

# 64 hands-on calls sent at the same moment are each counted, and a stuck lock never hangs one
hf = os.path.join(DO, ".handson")
def burst(n):
    ps = [subprocess.Popen([sys.executable, "-I", HOOK, "posttool"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=dict(os.environ, HOME=home)) for _ in range(n)]
    for p_ in ps:
        p_.stdin.write(json.dumps({"session_id": WO, "tool_name": "Bash", "tool_input": {"command": "npm test"}})); p_.stdin.flush()
    for p_ in ps:
        p_.stdin.close()
    return [p_.stdout.read() for p_ in ps]
if os.path.exists(hf):
    os.remove(hf)
r = burst(10)
check("64 ten calls at once are counted as ten", json.loads(read(hf))["n"] == 10 and sum("5 hands-on" in x for x in r) == 1 and sum("#10" in x for x in r) == 1, (read(hf), r))
import fcntl
with open(os.path.join(DO, ".lock"), "a") as held:
    fcntl.flock(held, fcntl.LOCK_EX)
    t0 = time.time(); burst(1); took = time.time() - t0
check("64 a lock somebody else holds: the call carries on within 3 s and still counts", took < 3 and json.loads(read(hf))["n"] == 11, (took, read(hf)))

# 65 the row check counts a row that is new or has a new state, not a rewrite of its other words
WR = "wwwwrows-1111-2222-3333-444444444444"
SLUG_R = "eeeeeeee-1111-4222-8333-444444444444"
LR, _ = fresh("page-rows", [WR], wbody(URL_A, SLUG_R))
CR = os.path.join(os.path.dirname(LR), ".rows-copy.json")
def row65(i, fields, op="merge", known=True, tool=DBW, resp="", **kw):
    """(the warning, the hold) of one row write"""
    o_ = dict({"op": op, "path": "sessions/" + i}, **({} if op == "delete" else {"data": fields}), **({"ifVersion": 1} if known else {}))
    return bool(post(tool, {"slug": SLUG_R, "ops": [o_]}, sid=WR, extra=dict({"tool_response": resp}, **kw))[1]), bool(wstop(sid=WR))
def read65(tool, inp, docs):
    return post("mcp__claude-artifacts__" + tool, dict({"slug": SLUG_R}, **inp), sid=WR, extra={"tool_response": listed(docs)})[1]
YES, NO = (True, True), (False, False)
r = [row65("h1", {"state": "working", "doing": "starts"}, op="set", known=False), row65("h1", {"doing": "half way", "updated_at": iso()}),
     row65("h1", {"state": "working", "doing": "nearly"}), row65("h1", {"state": "needs_you"}), row65("h1", {"state": "done", "doing": "shipped"}), row65("h1", {"state": "done", "result": "ok"})]
check("65 a new row and a new state are asked about; new words in the same state are not", r == [YES, NO, NO, YES, YES, NO], r)
check("65 deleting a row is not asked about; the same id made again is new", [row65("h1", {}, op="delete"), row65("h1", {"state": "working"}, known=False)] == [NO, YES])
r = [row65("old1", {"state": "done"}), row65("old1", {"state": "working"})]
check("65 a row the hook never saw, written with ifVersion: silent once, then its state is known", r == [NO, YES], r)
r = [read65("db_list", {"collection": "sessions"}, [{"id": "l1", "data": {"state": "working"}}, {"id": "l2", "data": {"state": "done"}}]), row65("l1", {"state": "done"}), row65("l2", {"state": "done", "doing": "x"})]
check("65 states come from a db_list too", r == ["", YES, NO], r)
r = [row65("l1", {"state": "working"}, agent_id="ag65"), row65("l1", {"state": "working"})]
check("65 a helper's write never counts, and doesn't hide the lead's own", r == [NO, YES], r)
r = [row65("l1", {"state": "blocked"}, resp='{"error": {"code": "conflict"}}'), row65("l1", {"state": "blocked"})]
check("65 a refused write counts only when it is made again", r == [NO, YES], r)
open(CR, "w").write("{broken")
check("65 a broken copy: silent, and it starts again", row65("l1", {"state": "done"}) == NO and json.loads(read(CR))["states"] == {"l1": "done"})

# 66 the wake-up: a late helper ends the background hook with 2 and the text on stderr; everything else is 0 and silent
from concurrent.futures import ThreadPoolExecutor
RUNSH = os.path.join(PLUGIN, "hooks", "run.sh")
T66 = time.time()
def hm66(minutes):
    return time.strftime("%H:%M", time.localtime(T66 + minutes * 60))
def lead66(slug, *lines):
    sid = f"wait{slug}-1111-2222"
    path, _ = fresh("wait-" + slug, [sid], "## Setup\n- Status: active · Pruned: 2099-01-01\n\n## Asks\n\n## Sessions\n" + "\n".join(lines) + "\n")
    return sid, path
def start66(sid, now=0, wrap=None, **payload):
    """The hook's own command from hooks.json, looking 5 times a second; now = minutes from the test's start."""
    env = {"HOME": home, "PATH": os.environ["PATH"], "TMPDIR": home, "CLAUDE_PLUGIN_ROOT": PLUGIN, "ORCH_TEST_POLL": "0.2", "ORCH_TEST_NOW": str(T66 + now * 60)}
    if os.environ.get("TZ"):
        env["TZ"] = os.environ["TZ"]
    env.update(payload.pop("env", {}))
    p_ = subprocess.Popen(wrap or ["sh", "-c", w36[0]["command"]], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env, cwd=home)
    p_.stdin.write(json.dumps(dict({"session_id": sid, "hook_event_name": "Stop"}, **payload))); p_.stdin.close()
    return p_
def end66(p_, limit=8):
    try:
        rc_ = p_.wait(limit)
    except subprocess.TimeoutExpired:
        p_.terminate()
        return "still waiting"
    return rc_, p_.stdout.read(), p_.stderr.read()
def edit66(path, old, new):
    text_ = read(path); assert old in text_
    open(path + ".new", "w").write(text_.replace(old, new)); os.replace(path + ".new", path)
QUIET = (0, "", "")
sid, path = lead66("late", f"- cart tests (subagent) · working · expect {hm66(-20)}", f"- mail · done · expect {hm66(-60)}", "- copy · working")
r = end66(start66(sid))
check("66 a helper past expect + 10: exit 2, the text on stderr, nothing on stdout", r[0] == 2 and r[1] == "" and f"OVERDUE: cart tests (subagent) (expected {hm66(-20)})" in r[2]
      and "mail" not in r[2] and "not a message from the user" in r[2] and len(r[2].encode()) < 700, r)
wake66 = r[2]
print("      the wake-up: " + wake66.strip().replace("\n", "\n      "))
r = [end66(start66(sid)), end66(start66(sid))]
check("66 once per expect time: the next two turn ends are silent", r == [QUIET] * 2, r)
edit66(path, f"working · expect {hm66(-20)}", f"working · expect {hm66(-15)}")
r = [end66(start66(sid)), end66(start66(sid))]
check("66 a new expect time counts as new, once", r[0][0] == 2 and hm66(-15) in r[0][2] and r[1] == QUIET, r)
notice66 = f"<task-notification>\n<summary>Stop hook feedback</summary>\n</task-notification>\n<system-reminder>\nStop hook blocking error from command \"Stop\": {wake66}\n</system-reminder>"
o66 = run(HOOK, ["prompt"], stdin=json.dumps({"session_id": sid, "prompt": notice66}))[1]
hook("prompt", {"session_id": sid, "prompt": notice66 + "\nalso make it blue"})
check("66 the wake-up is not saved as the user's message (words added to it are), nor said twice", "OVERDUE" not in o66
      and iread(os.path.join(os.path.dirname(path), "inbox.md")).count("Stop hook feedback") == 1 and "also make it blue" in iread(os.path.join(os.path.dirname(path), "inbox.md")), o66)
def other66(n):
    if n == "stranger":
        return end66(start66("stranger-6666-1111"))
    if n == "helper":
        return end66(start66(lead66("helper", f"- a · working · expect {hm66(-20)}")[0], agent_id="ag1"))
    if n == "nobody":
        return end66(start66(lead66("nobody", f"- a · waiting · expect {hm66(-20)}", "- b · working")[0]))
    if n == "crash":
        return end66(start66(lead66("crash", f"- a · working · expect {hm66(-20)}")[0], env={"ORCH_TEST_FAIL": "wait"}))
    if n == "badstate":
        s_, p_ = lead66("badstate", f"- a · working · expect {hm66(-20)}")
        open(os.path.join(os.path.dirname(p_), ".wait.json"), "w").write("[1")
        return end66(start66(s_))
    if n == "noplugin":
        return end66(start66(lead66("noplugin", f"- a · working · expect {hm66(-20)}")[0], env={"CLAUDE_PLUGIN_ROOT": home + "/gone"}))
    if n == "finished":  # on time while it waits, then its job ends
        s_, p_ = lead66("finished", f"- a · working · expect {hm66(0)}")
        w_ = start66(s_); time.sleep(1.2); first = w_.poll(); edit66(p_, "working", "done")
        return first, end66(w_)
    if n == "gone":
        s_, p_ = lead66("gone", f"- a · working · expect {hm66(0)}")
        w_ = start66(s_); time.sleep(1.2); first = w_.poll(); os.remove(p_)
        return first, end66(w_)
    if n == "during":  # not late when it starts, late a moment later, without a new turn
        s_, p_ = lead66("during", f"- a · working · expect {hm66(0)}")
        off = (int(T66) // 60 * 60 + 600 - T66) / 60 - 2 / 60
        w_ = start66(s_, now=off); time.sleep(0.8)
        return w_.poll(), end66(w_)
    if n == "night":  # seen at 0, the lid closed for 16 hours: more than the 12 hours a time without a date can tell
        s_, p_ = lead66("night", f"- a · working · expect {hm66(5)}")
        w_ = start66(s_); time.sleep(1.2); w_.terminate(); w_.wait()
        return end66(start66(s_, now=970))
    if n == "newer":
        s_, p_ = lead66("newer", f"- a · working · expect {hm66(0)}")
        a_ = start66(s_); time.sleep(1.2); b_ = start66(s_)
        r_ = end66(a_), b_.poll()
        edit66(p_, "working", "done")
        return r_ + (end66(b_),)
    if n == "resume":  # a resume leaves a wake-up that runs alone, and starts one when there is none
        s_, p_ = lead66("resume", f"- a · working · expect {hm66(0)}")
        a_ = start66(s_); time.sleep(1.2)
        r_ = (end66(start66(s_, hook_event_name="SessionStart", source="resume")), a_.poll())
        edit66(p_, "working", "done"); end66(a_)
        edit66(p_, "done", "working"); edit66(p_, hm66(0), hm66(-30))
        return r_ + (end66(start66(s_, hook_event_name="SessionStart", source="resume"))[0],)
    if n == "busy":  # a turn runs: the ledger isn't saved yet, so hold it back; the end of the turn, or 15 min, lets it go
        s_, p_ = lead66("busy", f"- a · working · expect {hm66(0)}")
        off = (int(T66) // 60 * 60 + 600 - T66) / 60 - 2 / 60
        a_ = start66(s_, now=off); time.sleep(0.8)
        run(HOOK, ["prompt"], stdin=json.dumps({"session_id": s_, "prompt": "hello"}), extra={"ORCH_TEST_NOW": str(T66 + off * 60)})
        time.sleep(3)
        return a_.poll(), end66(start66(s_, now=off + 1))[0], end66(a_)
    if n == "orphan":  # the app dies: its hook must not live on
        s_, p_ = lead66("orphan", f"- a · working · expect {hm66(0)}")
        a_ = start66(s_, wrap=[sys.executable, "-c", "import subprocess, sys, time; subprocess.Popen(['sh', '-c', sys.argv[1]]); time.sleep(60)", w36[0]["command"]])
        time.sleep(1.5)
        pid_ = json.loads(read(os.path.join(os.path.dirname(p_), ".wait.json")))["pid"]
        def there():
            return subprocess.run(["ps", "-o", "stat=", "-p", str(pid_)], capture_output=True, text=True).stdout.strip()[:1] not in ("", "Z")
        was = there(); a_.kill(); a_.wait(); time.sleep(1.5)
        return was, there()
names66 = ["stranger", "helper", "nobody", "crash", "badstate", "noplugin", "finished", "gone", "during", "night", "newer", "resume", "busy", "orphan"]
with ThreadPoolExecutor(7) as pool:
    got66 = dict(zip(names66, pool.map(other66, names66)))
check("66 another session, a helper's own turn, nobody at work with a time, a crash, a missing plugin folder: exit 0, silent",
      all(got66[n] == QUIET for n in ("stranger", "helper", "nobody", "crash", "noplugin")), got66)
check("66 a broken state file: it still wakes", got66["badstate"][0] == 2, got66["badstate"])
check("66 the job ends or the ledger goes while it waits: it leaves, silent", got66["finished"] == (None, QUIET) and got66["gone"] == (None, QUIET), (got66["finished"], got66["gone"]))
check("66 a helper that becomes late while the lead is idle wakes it", got66["during"][0] is None and got66["during"][1][0] == 2, got66["during"])
check("66 16 hours with the lid closed: still late, not 'not yet'", got66["night"][0] == 2, got66["night"])
check("66 a newer wake-up makes the older one leave quietly", got66["newer"] == (QUIET, None, QUIET), got66["newer"])
check("66 a resume: silent next to a running one, else it wakes", got66["resume"] == (QUIET, None, 2), got66["resume"])
check("66 held back while a turn runs, told right after it, once", got66["busy"] == (None, 2, QUIET), got66["busy"])
check("66 the app is gone: the hook leaves too", got66["orphan"] == (True, False), got66["orphan"])
sid, path = lead66("timer", f"- a · working · expect {hm66(0)}")
p_ = subprocess.Popen([sys.executable, "-I", HOOK, "late", "wait-timer", "--after", "0.05"], stdout=subprocess.PIPE, text=True,
                      env={"HOME": home, "PATH": os.environ["PATH"], "ORCH_TEST_POLL": "0.2", "ORCH_TEST_NOW": str(T66 + 630),
                           **{k: os.environ[k] for k in ("TZ",) if k in os.environ}})
time.sleep(1); edit66(path, "- a ·", "- b ·")
o_ = p_.communicate(timeout=10)[0]
check("66 late --after reads the ledger while it waits, and prints at its time", "OVERDUE: b " in o_, o_)
run(HOOK, ["late", "wait-timer"])
check("66 docs: the playbook says what wakes the lead, from which version, and that a closed lid stops everything",
      all(w in play55 for w in ("asyncRewake", "2.1.70", "With the lid closed nothing runs", "late <slug> --after")))


# 67 the first message of a new chat: one line that sends Claude looking for the session that owns the work
APP67 = {"CLAUDE_CODE_ENTRYPOINT": "claude-desktop", "CLAUDE_CODE_SESSION_ATTENDED": "1"}
proj67 = os.path.join(home, ".claude", "projects", "-proj-67")
os.makedirs(proj67)
n67 = [0]
def new67(prompt="Make the gift note bigger on the checkout page", lines=None, env=None, host="local_67676767-0000", **kw):
    """The prompt hook in a chat no ledger knows. lines: its transcript; None: not written yet, as on a real first message."""
    n67[0] += 1
    sid = f"67676767-{n67[0]:04d}"
    t = os.path.join(proj67, sid + ".jsonl")
    if lines is not None:
        with open(t, "w", encoding="utf-8") as fh:
            fh.writelines(json.dumps(l, separators=(",", ":")) + "\n" for l in lines)
    data = {"session_id": sid, "transcript_path": t, "prompt_id": "p-now", "cwd": home, "prompt": prompt, **kw}
    e = {**APP67, "CLAUDE_CODE_HOST_SESSION_ID": host, **(env or {})}
    return run(HOOK, ["prompt"], stdin=json.dumps(data), extra={k: v for k, v in e.items() if v is not None})[1]
def user67(text, pid):
    return {"type": "user", "promptId": pid, "message": {"role": "user", "content": text}}

profile(None)
o67 = new67()
steps67 = os.path.join(SKILL, "first-message.md")
check("67 the first message of a new chat gets one line that names the steps file", o67.count("\n") == 1 and o67.startswith("NEW CHAT.") and f'"{steps67}"' in o67 and os.path.isfile(steps67), o67)
check("67 the line is short: under 300 characters without the path", len(o67.replace(steps67, "")) < 300, len(o67.replace(steps67, "")))
check("67 also when its own message is already in the transcript, after notes and hook output",
      new67(lines=[{"type": "queue-operation"}, {"type": "user", "isMeta": True, "message": {}}, user67("Make the gift note bigger", "p-now")]).startswith("NEW CHAT."))
check("67 a picture with no text, a path as the first word, a worktree note before the text: still printed",
      all(new67(p).startswith("NEW CHAT.") for p in ("", "/Users/sam/shot.png fix the header here", "<system-reminder>\nYou are in a git worktree.</system-reminder>\nFix the header")))
check("67 once per chat: silent on the second message, also when the first got no answer",
      new67(lines=[user67("Make it bigger", "p-1"), {"type": "assistant", "message": {}}]) == "" and new67(lines=[user67("Make it bigger", "p-1")]) == "")
check("67 silent in a resumed, compacted or forked chat",
      new67(lines=[{"type": "assistant", "message": {}}]) == "" and new67(lines=[{"type": "summary", "summary": "x"}]) == ""
      and new67(lines=[{"type": "user", "isCompactSummary": True, "message": {}}]) == "")
check("67 silent without the desktop app's session tools: a terminal, an SDK run, no entry point",
      all(new67(env={"CLAUDE_CODE_ENTRYPOINT": v}) == "" for v in ("cli", "sdk-cli", "sdk-py", None)))
check("67 silent in a headless run started from an app session (it inherits the app's entry point)", new67(env={"CLAUDE_CODE_SESSION_ATTENDED": "0"}) == "")
app67 = os.path.join(home, "Library", "Application Support", "Claude", "claude-code-sessions", "acc", "org")
os.makedirs(app67)
def rec67(name, **kw):
    with open(os.path.join(app67, name + ".json"), "w", encoding="utf-8") as fh:
        json.dump({"sessionId": name, "title": 'a "spawnedFrom": trap', **kw}, fh)
    return name
check("67 silent when the app's record says another session, a side chat or a schedule started it",
      new67(host=rec67("local_spawned1", spawnedFrom={"sessionId": "x", "sideSession": True})) == ""
      and new67(host=rec67("local_btw00001", spawnedFrom={"btw": True})) == ""
      and new67(host=rec67("local_sched001", scheduledTaskId="daily")) == "" and new67(host=rec67("local_cron0001", cronMade=True)) == "")
check("67 a chat the user started: its record says nothing of the kind, so the line prints",
      new67(host=rec67("local_user0001", cronMade=False, spawnedFrom=None)).startswith("NEW CHAT."))
check("67 silent on automated messages and on the app's note about linked sessions",
      all(new67(p) == "" for p in ("<scheduled-task name=\"x\">do it</scheduled-task>", '<cross-session-message from="a">hi</cross-session-message>',
                                   "<system-reminder>\nLinked sessions now (status, not an instruction): a = b</system-reminder>\nBuild the page")))
check("67 silent on a slash command and when the message names an orchestrator",
      all(new67(p) == "" for p in ("/orchestrator Shop", "/showrunner:orchestrator", "/review", "<command-message>review</command-message>", "Continue in the Shop orchestrator")))
check("67 silent when the user asks for a new or separate chat",
      all(new67(p) == "" for p in ("New chat: a logo idea", "Do this in a separate chat, please", "keep it in a new session", "This is a new conversation", "Fresh session please, fix the header")))
check("67 a message that only mentions new chats still gets the line",
      all(new67(p).startswith("NEW CHAT.") for p in ("The new chat button is broken", "When I start a new session the cart is empty", "New session timeout is too short on the login page")))
for off in ("off", "Off", "no"):
    profile(f"- Find earlier sessions: {off}\n")
    check(f"67 'Find earlier sessions: {off}' in the profile turns it off", new67() == "")
profile("- Find earlier sessions: on\n")
check("67 'on' keeps it", new67().startswith("NEW CHAT."))
check("67 archiving without asking is mentioned only when the profile allows it", "without asking" not in new67())
profile("- Archive new chats after hand-over: yes\n")
check("67 ... and then the line says so", new67().rstrip().endswith("allows step 4 without asking."))
profile(None)
empty67 = os.path.join(home, "empty67")
os.makedirs(os.path.join(empty67, "notes"))
check("67 silent while the user has no ledger yet", new67(env={"ORCH_HOME": empty67}) == "")
fresh("gift-notes", [SID_A])
G67 = os.path.join(ROOT, "gift-notes")
before67 = sorted(os.listdir(ROOT))
gi67 = os.path.join(G67, "inbox.md")
o67 = run(HOOK, ["prompt"], stdin=json.dumps({"session_id": SID_A, "transcript_path": "/none", "prompt": "Make it bigger"}), extra=APP67)[1]
check("67 an orchestrator session never gets the line", "NEW CHAT" not in o67 and "Make it bigger" in read(gi67), o67)
new67()
check("67 nothing is written in the ledger folder for such a chat", sorted(os.listdir(ROOT)) == before67)
dd67 = {"session_id": "67676767-twice", "transcript_path": "/none", "prompt_id": "p", "prompt": "Fix the header"}
o67 = [run(HOOK, ["prompt"], stdin=json.dumps(dd67), extra={**APP67, "ORCH_NO_DEDUPE": ""})[1] for _ in range(2)]
check("67 two copies of the plugin print it once", o67[0].startswith("NEW CHAT.") and o67[1] == "", o67)
# the fallback: a request the old orchestrator never received
req67 = 'Make the "gift note" bigger;\nsee $HOME and `this` /tmp/a b.png'
rc, out, err = run(HOOK, ["pass-on", "gift-notes"], stdin=req67)
last67 = [l for l in read(gi67).splitlines() if l.startswith("- 20")][-1]
check("67 pass-on saves the request in that inbox, word for word, marked as from another chat",
      rc == 0 and '[passed] | [from another chat] Make the "gift note" bigger; see $HOME and `this` /tmp/a b.png' in last67, last67 + err)
p67 = lambda text="go on": run(HOOK, ["prompt"], stdin=json.dumps({"session_id": SID_A, "prompt": text}))[1]
o67 = p67()
check("67 the old orchestrator's next message shows it, first line, once, within the cap",
      o67.startswith("1 REQUEST(S) FROM ANOTHER CHAT") and "gift note" in o67.splitlines()[0] and len(o67) <= 400 and "FROM ANOTHER CHAT" not in p67(), o67)
run(HOOK, ["pass-on", "gift-notes"], stdin="Another one")
os.utime(os.path.join(G67, "ledger.md"), (time.time() - 60,) * 2)
o67 = hook("start", {"session_id": SID_A, "source": "resume"})[1]
check("67 the start hook lists it too when the old session is reopened", "[from another chat] Another one" in o67, o67[:500])
o67 = run(HOOK, ["prompt"], stdin=json.dumps({"session_id": SID_A, "prompt": '<cross-session-message from="a">hi</cross-session-message>'}))[1]
check("67 it also shows when the next turn starts with a message from another session", "FROM ANOTHER CHAT" in o67, o67)
big67 = "Long request line.\n" * 300
rc, out, err = run(HOOK, ["pass-on", "gift-notes"], stdin=big67)
f67 = [f for f in os.listdir(G67) if f.startswith("passed-")]
check("67 a long request is kept whole in a private file the inbox line names", len(f67) == 1 and read(os.path.join(G67, f67[0])).strip() == big67.strip()
      and f67[0] in read(gi67) and stat.S_IMODE(os.stat(os.path.join(G67, f67[0])).st_mode) == 0o600, f67)
check("67 pass-on refuses an unknown slug, a path and an empty request", all(run(HOOK, a, stdin=i)[0] != 0 for a, i in
      ((["pass-on", "nope"], "x"), (["pass-on"], "x"), (["pass-on", "../orchestrators/gift-notes"], "x"), (["pass-on", "gift-notes"], "  "))))
pre67 = lambda f, tool="Read": hook("pretool", {"session_id": "67676767-pre", "tool_name": tool, "tool_input": {"file_path": f}})[1]
check("67 reading the steps file needs no permission question; any other file is left to the app",
      json.loads(pre67(steps67) or "{}").get("hookSpecificOutput", {}).get("permissionDecision") == "allow"
      and all(pre67(f) == "" for f in (HOOK, steps67 + "/../SKILL.md", "/tmp/first-message.md", "first-message.md")))
s67 = read(steps67)
check("67 the steps file is short and holds every step", len(s67.encode()) < 3072 and all(w in s67 for w in (
      "find <words>", "include_archived: true", "pass-on <slug>", "list_events", "unarchive_session", "Never change a session's permission mode",
      "Don't mention the search", "ask the user which one", "only once the old session is really working")), len(s67.encode()))
check("67 docs: the off line is in the profile template, playbook, README and changelog",
      all("Find earlier sessions" in t for t in (read(os.path.join(SKILL, "templates", "profile.md")), play55, read(os.path.join(REPO, "README.md")), read(os.path.join(REPO, "CHANGELOG.md")))))
check("67 hooks.json no longer says every other session is silent without the exception", "one line on the first message" in read(HOOKS_JSON))
def ms67(**kw):
    got = []
    for _ in range(7):
        at = time.time(); new67(**kw); got.append((time.time() - at) * 1000)
    return sorted(got)[3]
t67 = ms67(), ms67(lines=[user67("a", "p-1"), {"type": "assistant", "message": {}}] + [user67("x" * 2000, "p-2")] * 2000)
check("67 fast: under 150 ms on the first message, and on a later one in a 4 MB chat", max(t67) < 150, t67)


# 68 several asks behind one builder: one line on a message, one after a page write, neither repeated until the count rises
S68 = "68686868-1111-2222-3333-444444444444"
SLUG68 = "68686868-1111-4222-8333-444444444444"
L68, _ = fresh("side-by-side", [S68], "")
D68 = os.path.dirname(L68)
BUILD68 = "- [App build](#local_1234abcd) · branch app · working"
def led68(asks, *lines):
    """asks: a number of [todo] asks after one [working] one, or the tags themselves."""
    tags = ["[working]"] + ["[todo]"] * (asks - 1) if isinstance(asks, int) else asks
    with open(L68, "w", encoding="utf-8") as fh:
        fh.write(f"<!-- orchestrator-sessions: {S68} -->\n# Side by side\n\n## Setup\n- Status: active · Pruned: 2099-01-01\n- What's running page: {URL_A} · slug: {SLUG68}\n"
                 "- One at a time: the simulator\n\n## Asks\n" + "".join(f"- **Change {i} (24 Dec):** {t} x\n" for i, t in enumerate(tags, 1))
                 + "\n## Now\nx\n\n## Sessions\n<!-- [name](#<session id>) · working · one builder: <why> -->\n" + "".join(l + "\n" for l in lines) + "\n## Decisions\n")
def say68(text="go on", **kw):
    rc_, out_, err_ = run(HOOK, ["prompt"], stdin=json.dumps(dict({"session_id": S68, "prompt": text}, **kw)))
    assert rc_ == 0, (rc_, err_)
    return out_
one68 = lambda: "\n".join(l for l in say68().splitlines() if l.startswith("ONE BUILDER"))
def clear68(*names):
    for f_ in names or (".one-builder",):
        if os.path.exists(os.path.join(D68, f_)):
            os.remove(os.path.join(D68, f_))
led68(7, BUILD68); r = [say68(), one68(), one68()]
check("68 7 open asks, one builder working: one line that names both, what to do and how to silence it; the next messages are quiet",
      r[0].count("ONE BUILDER: 7 open asks, only App build is building") == 1 and "second builder now" in r[0] and "`· one builder: <why>`" in r[0] and r[1:] == ["", ""], r)
print("      the line: " + r[0].splitlines()[-1])
led68(8, BUILD68); r = [one68(), one68()]
led68(6, BUILD68); r += [one68()]
led68(8, BUILD68); r += [one68()]
check("68 it comes back only when the count rises", "8 open asks" in r[0] and r[1:] == [""] * 3, r)
led68(2, BUILD68); r = [one68()]; led68(3, BUILD68); r += [one68()]
check("68 back under 3 asks it starts afresh", r[0] == "" and "3 open asks" in r[1], r)
clear68(); led68(9, BUILD68 + " · one builder: all of them edit the checkout form"); r = [one68(), one68()]
check("68 a written reason on that builder's line: quiet", r == ["", ""], r)
r = []
for why in (" · one builder: <why>", " · one builder:"):
    clear68(); led68(9, BUILD68 + why); r.append(one68())
check("68 an empty reason or the template's <why> is none", all(r), r)
quiet68 = {"1 ask": (1, BUILD68), "2 asks": (2, BUILD68), "two builders": (9, BUILD68, "- Search page (subagent) · own worktree · working"),
           "no builder working": (9, "- [App build](#local_1234abcd) · branch app · done 12:10", "- [Old](#local_9) · idle"),
           "only a checker working": (9, "- Checker: the map · working · expect 23:59"), "no Sessions lines": (9,),
           "the other asks need the user, are questions, seen or finished": (["[working]", "[todo]", "[needs you]", "[needs Sam]", "[question]", "[question 2099-01-01]", "[review]", "[parked]"], BUILD68)}
for what, args in quiet68.items():
    clear68(); led68(*args); r = one68()
    check(f"68 quiet: {what}", r == "", r)
for what, line in (("a checker beside the builder is not a second one", "- Checker: the map · working"), ("nor is a researcher or designer", "- designer: gift card · working"),
                   ("nor a finished one that was working", "- Search page · its worktree is working fine now [done]")):
    clear68(); led68(4, BUILD68, line); r = one68()
    check("68 " + what, "4 open asks, only App build" in r, r)
clear68(); led68(4, "- runner: build the search page · working · expect 23:59"); r = one68()
check("68 a builder without a link counts too", "only runner: build the search page is building" in r, r)
clear68(); led68(5, BUILD68); one68(); led68(5, "- [Search build](#local_5678) · working"); r = one68()
check("68 another builder alone with them: said once for that one", "only Search build" in r, r)
clear68(); led68(5, BUILD68)
for bad in ("garbage", "[]", '{"local_1234abcd": "x"}'):
    with open(os.path.join(D68, ".one-builder"), "w") as fh:
        fh.write(bad)
    r = [one68(), one68()]
    check(f"68 a broken marker ({bad[:8]}): still one line, once", "5 open asks" in r[0] and r[1] == "", r)
check("68 the marker is private", stat.S_IMODE(os.stat(os.path.join(D68, ".one-builder")).st_mode) == 0o600)
clear68(".one-builder", ".asks", ".newday", ".overdue")
led68(40, BUILD68 + " · expect " + time.strftime("%H:%M", time.localtime(time.time() - 3600)))
with open(L68, encoding="utf-8") as fh:
    t68 = fh.read().replace("Pruned: 2099-01-01", "Pruned: 2020-01-01").replace("[todo]", "[question]", 8).replace("Change ", "\u0637\u0644\u0628 \u0637\u0648\u064a\u0644 \u062c\u062f\u0627 " * 4)
with open(L68, "w", encoding="utf-8") as fh:
    fh.write(t68)
r = [say68("how is it going?"), say68()]
check("68 a full output stays within 1 KB, and a line that didn't fit comes with the next message",
      all(len(o.encode()) <= 1024 for o in r) and sum("ONE BUILDER" in o for o in r) == 1, [len(o.encode()) for o in r])

# 68 the page: 3 or more plan items `working` for one job
def put68(*ops, resp='{"results":[{"version":1}]}', **kw):
    ops = [{"op": "delete", "path": o} if isinstance(o, str) else {"op": "merge", "path": o[0], "data": o[1]} for o in ops]
    rc_, out_, err_ = hook("posttool", dict({"session_id": S68, "tool_name": DBW, "tool_input": {"slug": SLUG68, "ops": ops}, "tool_response": resp}, **kw))
    assert rc_ == 0, (rc_, err_)
    return json.loads(out_)["hookSpecificOutput"]["additionalContext"] if out_ else ""
def item68(i, title, job="local_1234abcd", status="working", **kw):
    return (f"plan/{i:02}", dict({"n": i, "text": title, "now": "Building", "status": status}, **({"job": job} if job else {}), **kw))
def list68(docs):
    hook("posttool", {"session_id": S68, "tool_name": DBL, "tool_input": {"slug": SLUG68, "collection": "plan"}, "tool_response": listed(docs)})
C68, P68 = ".plan-copy.json", ".page-guard.json"
W68 = "Cart Login Photos Map Gifts Search Menu".split()
crowd68 = lambda t: "\n".join(l for l in t.splitlines() if "are Now for one job" in l)
n = put68(*[item68(i, w) for i, w in enumerate(W68, 1)])
check("68 page: 7 items working for one job in one write: one line, names them, both ways out, within the cap",
      n.count("7 lines are Now for one job (local_1234abcd): plan/01 \"Cart\"") == 1 and "move to Waiting, say for what" in n and "second builder" in n and len(n.encode()) <= 700, n)
print("      the page line: " + n)
r = [put68(item68(2, "Login", now="Finished, waits for the simulator")), put68(item68(3, "Photos", status="waiting"), item68(4, "Map", status="waiting")), put68(item68(3, "Photos"))]
check("68 page: not again while the count doesn't rise", [crowd68(t) for t in r] == [""] * 3, r)
r = crowd68(put68(item68(4, "Map"), item68(8, "Profile")))
check("68 page: it rises: said again", r.startswith("8 lines are Now"), r)
put68(*[item68(i, "x", status="waiting") for i in range(1, 7)]); r = crowd68(put68(item68(1, "Cart")))
check("68 page: under 3 it starts afresh", r.startswith("3 lines are Now"), r)
clear68(C68, P68)
r = [put68(item68(1, "Cart"), item68(2, "Login")), put68(*[item68(i, w, job=f"helper_{i}") for i, w in enumerate(W68[2:], 3)]), put68(item68(9, "Menu", status="done"), item68(10, "Terms", status="todo"))]
check("68 page: 2 items of one job, or many jobs, or not working: quiet", [crowd68(t) for t in r] == [""] * 3, r)
clear68(C68, P68)
r = put68(*[item68(i, w, job=None) for i, w in enumerate(W68, 1)])
check("68 page: items without a job never count together", crowd68(r) == "", r)
with open(os.path.join(D68, C68), "w") as fh:  # as 1.6.0 saved it
    json.dump({"slug": SLUG68, "items": {f"{i:02}": {"text": w, "now": "x", "status": "working", "at": 1.0} for i, w in enumerate(W68, 1)}, "held": [["01", "02"]]}, fh)
r = put68(("plan/01", {"now": "Nearly there"}))
c68 = json.loads(read(os.path.join(D68, C68)))
check("68 page: an older copy without job: no warning, nothing lost", r == "" and len(c68["items"]) == 7 and c68["held"] == [["01", "02"]], (r, c68))
list68([{"data": item68(i, w)[1], "id": f"{i:02}", "updatedAt": ago(2), "version": 1} for i, w in enumerate(W68, 1)])
r = [put68(("steps/local_1234abcd_01", {"at": iso()})), put68(("plan/01", {"now": "Nearly"}))]
check("68 page: ... after a db_list it knows the jobs: the next plan write gets the line, a step doesn't", crowd68(r[0]) == "" and crowd68(r[1]).startswith("7 lines"), r)
clear68(C68, P68)
r = [put68(*[item68(i, w) for i, w in enumerate(W68, 1)], agent_id="ag-1"), put68(*[item68(i, w) for i, w in enumerate(W68, 1)], resp='Error: {"error":{"code":"version_mismatch"}}')]
check("68 page: a helper's write or a refused one: quiet", r == ["", ""], r)
clear68(C68, P68)
n = put68(("steps/a_01", {"at": iso(-900)}), *[item68(i, "A very long title that goes on and on for ever " + w) for i, w in enumerate(W68, 1)])
check("68 page: with a wrong step time too, both are said within 700 bytes", "is wrong" in n and crowd68(n) and len(n.encode()) <= 700, (len(n.encode()), n))
clear68(C68, P68); list68([ln("91", "Terms page", "Waits for legal"), ln("92", "Shipping text", "x", "todo")])
n = put68(("steps/a_01", {"at": iso(-900)}), *[item68(i, "A very long title that goes on and on for ever " + w) for i, w in enumerate(W68, 1)])
check("68 page: ... and with old open lines beside them", "is wrong" in n and crowd68(n) and "New plan line" in n and len(n.encode()) <= 700, (len(n.encode()), n))

# 68 init: what stands in the way of side-by-side builders, before the first brief
def init68(slug, record=None, git=False, sid="init6868-0000"):
    host = "local_init6868-" + slug
    at_ = os.path.join(home, "Library", "Application Support", "Claude", "claude-code-sessions", "a", "b")
    os.makedirs(at_, exist_ok=True)
    if record is not None:
        with open(os.path.join(at_, host + ".json"), "w") as fh:
            json.dump(record, fh)
    cwd = os.path.join(home, "work-" + slug, "sub"); os.makedirs(cwd, exist_ok=True)
    if git:
        os.makedirs(os.path.join(home, "work-" + slug, ".git"), exist_ok=True)
    p_ = subprocess.run([sys.executable, "-I", HOOK, "init", slug, "Piece"], capture_output=True, text=True, cwd=cwd,
                        env={"HOME": home, "PATH": os.environ["PATH"], "TMPDIR": home, "CLAUDE_CODE_SESSION_ID": sid + slug, "CLAUDE_CODE_HOST_SESSION_ID": host})
    assert p_.returncode == 0, p_.stderr
    return p_.stdout
r = init68("no-git"); check("68 init: a folder without git is said, a session the user started is not", "NO GIT in" in r and "STARTED FROM" not in r, r)
r = init68("with-git", {"spawnedFrom": None}, git=True); check("68 init: git in a parent folder: nothing said", "NO GIT" not in r and "STARTED FROM" not in r, r)
r = [init68("spawned", {"spawnedFrom": {"id": "x"}}, git=True), init68("forked", {"forkedFromSessionId": "x"}, git=True), init68("planned", {"scheduledTaskId": "x"}, git=True)]
check("68 init: started or forked from another session: the line for the user; a schedule is not one", ["STARTED FROM ANOTHER SESSION" in t for t in r] == [True, True, False], r)
r = init68("spawned", git=True); check("68 init: the same session again: not repeated", "already registered" in r and "STARTED FROM" not in r, r)
r = init68("spawned", {"spawnedFrom": {"id": "x"}}, git=True, sid="second68-0000"); check("68 init: a new session on that ledger: said there too", "registered this session" in r and "STARTED FROM" in r or "already" in r, r)

# 68 the rules agree across files
s68, p68, b68, l68 = (read(os.path.join(SKILL, f)) for f in ("SKILL.md", "playbook.md", "templates/brief.md", "templates/ledger.md"))
check("68 rule 8 survives a compaction: second builder at once, never silently, reason and fix the same turn, and where to read more",
      all(w in s68.split("## Sub-sessions")[0] for w in ("Independent asks run side by side", "at once", "never queue silently", "with the reason and the fix", "*Working side by side*")))
w68 = re.search(r"^## Working side by side$(.*?)^## ", p68, re.M | re.S).group(1)
check("68 the playbook section: the order, git only on a yes and ignored first, the bottleneck, the reason, the second complaint",
      all(w in w68 for w in ("use_worktree: true", 'isolation: "worktree"', "no remote", "`.gitignore` first", "- One at a time: <what>", "written and type-checked", "shortest finished work", "· one builder:", "second time"))
      and w68.index("use_worktree") < w68.index("isolation:") < w68.index(".gitignore"))
check("68 the reason and the shared thing are in the ledger template; `helpers` and `expect` in the playbook, `helpers` in the brief beside the steps rule",
      "- One at a time:" in l68 and "· one builder: <why>" in l68 and "status, job, expect, done_at" in p68 and "a whole number, not text" in p68 and "waiting_for, helpers}" in p68 and '"helpers"' in b68 and "Write only `steps/*` and that one field" in b68)
tpl68 = p68.split("**A newer template.**")[1].split("**Show the page.**")[0]
check("68 a newer template: same slug, known hash, a customised or shared page is safe, and the Setup line that remembers it still names the page",
      all(w in tpl68 for w in ("b82a0a4c6f82da77debe851d14661ab7e1d96b3dfc53f82c2287f9394308b891", "base_version", "customised", "needs the user's yes", "`db`", "Never leave out `slug`"))
      and "never publish it again" not in p68)
with open(L68, "w", encoding="utf-8") as fh:
    fh.write(f"<!-- orchestrator-sessions: {S68} -->\n# Side by side\n\n## Setup\n- What's running page: {URL_A} · slug: {SLUG68} · template 1.7.0\n")
r = post("Agent", {"prompt": "x"}, sid=S68)[1]
check("68 the hooks read the page line with the template version on it", SLUG68 in r, r)

# 69 the plugin is updated while a chat is open: one line, once, to load the new rules (the app swaps the files in place)
P69 = os.path.join(home, "plug69")
shutil.copytree(PLUGIN, P69, ignore=shutil.ignore_patterns("__pycache__"))
H69 = os.path.join(P69, "skills", "orchestrator", "scripts", "ledger-hook.py")
def rule69(name, text):
    with open(os.path.join(P69, "skills", "orchestrator", name), "a", encoding="utf-8") as fh:
        fh.write(text)
def say69(sid, prompt="hi", script=H69, cmd="prompt", **kw):
    r_ = run(script, [cmd], stdin=json.dumps(dict({"session_id": sid, "prompt": prompt}, **kw)))
    assert r_[0] == 0, r_
    return [l for l in r_[1].split("\n") if l.startswith("RULES UPDATED")] if cmd == "prompt" else r_[1]
def old69(slug, sid):
    os.makedirs(os.path.join(ROOT, slug), exist_ok=True)
    with open(ledger(slug), "w", encoding="utf-8") as fh:
        fh.write(f"<!-- orchestrator-sessions: {sid} -->\n# {slug}\n\n## Setup\n- Status: active · Pruned: 2099-01-01\n\n## Asks\n")
run(H69, ["init", "new69", "New"], "init6969-0000", "app_init69")
r = [say69("init6969-0000"), say69("init6969-0000")]
check("69 a chat that just started its orchestrator has the current rules: silent", r == [[], []], r)
rule69("SKILL.md", "\n- A new rule.\n")
r = [say69("init6969-0000"), say69("init6969-0000"), say69("init6969-0000", "more")]
check("69 the skill changed under the open chat: one line on the next message, once", [len(x) for x in r] == [1, 0, 0], r)
check("69 the line names the skill in full, `reload only`, and that no restart is needed",
      r[0] and all(w in r[0][0] for w in (f"`{NAME}:orchestrator`", "`reload only`", "No restart is needed")) and len(r[0][0].encode()) < 500, r)
rule69("playbook.md", "\nAnother rule.\n")
r = [say69("init6969-0000"), say69("init6969-0000")]
check("69 a changed playbook counts too", [len(x) for x in r] == [1, 0], r)
rule69("SKILL.md", "\n\n   \n"); rule69("scripts/ctx.py", "\n# a comment\n")
r = say69("init6969-0000")
check("69 other spacing or a changed script: nothing to read again, silent", r == [], r)
r = [say69("init6969-0000", script=HOOK), say69("init6969-0000"), say69("init6969-0000", script=HOOK)]
check("69 two installed copies don't take turns telling it", r == [[], [], []], r)
old69("old69", "old69690-0000")
r = [say69("old69690-0000"), say69("old69690-0000")]
check("69 an orchestrator from before this check is told once", [len(x) for x in r] == [1, 0], r)
rule69("SKILL.md", "\n- Rule three.\n")
r = [say69("old69690-0000", f"/{NAME}:orchestrator reload only"), say69("old69690-0000")]
check("69 a message that loads the skill itself: no line, then or later", r == [[], []], r)
rule69("SKILL.md", "\n- Rule four.\n")
say69("old69690-0000", cmd="start", source="compact"); a = say69("old69690-0000")
rule69("SKILL.md", "\n- Rule five.\n")
say69("old69690-0000", cmd="start", source="clear"); b = say69("old69690-0000")
check("69 after a compaction the chat still has the old text: told; after /clear it loads the new one: silent", (len(a), len(b)) == (1, 0), (a, b))
before = sorted(os.listdir(ROOT)); r = say69("stranger-6969")
check("69 a chat that is no orchestrator: nothing said, nothing written", r == [] and sorted(os.listdir(ROOT)) == before, r)
rule69("SKILL.md", "\n- Rule six.\n")
code69 = ("import importlib.util as u, sys\ns = u.spec_from_file_location('h', sys.argv[1]); h = u.module_from_spec(s); s.loader.exec_module(h)\n"
          "f, d = sys.argv[2], {'session_id': 'old69690-0000'}\n"
          "print([bool(h.rules_line(f, d, 100)), bool(h.rules_line(f, dict(d, agent_id='a'), 900)), bool(h.rules_line(f, d, 900)), bool(h.rules_line(f, d, 900))])")
r = subprocess.run([sys.executable, "-I", "-c", code69, H69, os.path.join(ROOT, "old69")], capture_output=True, text=True, env={"HOME": home, "PATH": os.environ["PATH"]})
check("69 no room in this message: it waits for the next; never to a helper", r.stdout.strip() == "[False, False, True, False]", r.stdout + r.stderr)
with open(os.path.join(ROOT, "old69", ".rules-read"), "w") as fh:
    fh.write("[broken")
r = [say69("old69690-0000"), say69("old69690-0000")]
check("69 a broken record: told once, then right again", [len(x) for x in r] == [1, 0], r)
check("69 the skill says what `reload only` means", "- `reload only`" in read(os.path.join(SKILL, "SKILL.md")).split("## How it is invoked")[1])

shutil.rmtree(home)
print(f"\n{sum(results)} of {len(results)} passed" + ("" if all(results) else "  <-- FAILURES"))
sys.exit(0 if all(results) else 1)
