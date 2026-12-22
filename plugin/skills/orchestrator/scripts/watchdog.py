#!/usr/bin/env python3
"""Optional stall watchdog for orchestrators (macOS). Plain Python: no model calls, no network.

Nothing starts this by itself. If you want it, a LaunchAgent that you install runs it every
10 minutes (see playbook.md, "Stall watchdog"). Why: a helper that stops on a question while
the computer sleeps is otherwise noticed only when you next write.

Each run reads every ledger (~/.claude/orchestrators/*/ledger.md, plus registered
<project>/docs/dev/ledger.md files under the profile's "Watch folders", two levels deep) and:
  - for each Sessions line that is `working` past `expect HH:MM` + 10 min, once: a macOS
    notification "<ledger>: <helper> N min late" (a sound only past 60 min) and a [watchdog]
    line in that orchestrator's inbox.md, which the prompt hook prints on the lead's next turn.
    A project ledger gets its inbox under ~/.claude/orchestrators/.watchdog/local/.
  - for items under "Needs you" older than 2 h ("since 16 Dec 11:35", else first seen by the
    watchdog), once each: one notification per run.
State and log: ~/.claude/orchestrators/.watchdog/ (state.json, watchdog.log).
Tests: ORCH_TEST_NOW sets the clock; ORCH_WATCHDOG_NOTIFY=print prints the notification
instead of calling osascript; ORCH_WATCH_DIRS (os.pathsep list) replaces "Watch folders".
"""
import glob
import importlib.util
import json
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location("ledger_hook", os.path.join(HERE, "ledger-hook.py"))
H = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(H)

LOUD_MIN = 60
NEEDS_HOURS = 2
KEEP_STATE_DAYS = 3
LOG_MAX = 256 * 1024
WORK = os.path.join(H.ROOT, ".watchdog")
STATE = os.path.join(WORK, "state.json")
LOG = os.path.join(WORK, "watchdog.log")
MONTHS = {m: i + 1 for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())}
SINCE = re.compile(r"\bsince\s+(\d{1,2})\s+([A-Za-z]{3})[a-z]*\.?(?:\s+(\d{1,2}):(\d{2}))?", re.I)


def ledgers():
    """(name, hit) for every ledger: the orchestrator folders, then registered repo-local ones."""
    out = []
    for folder in H.folders():
        path = os.path.join(folder, "ledger.md")
        if os.path.isfile(path):
            out.append({"folder": folder, "path": path, "local": False})
    dirs = os.environ.get("ORCH_WATCH_DIRS")
    bases = dirs.split(os.pathsep) if dirs is not None else [os.path.expanduser(p.strip()) for p in H.profile_option("Watch folders").split(",")]
    for base in filter(None, bases):
        for pat in ("*/docs/dev/ledger.md", "*/*/docs/dev/ledger.md"):
            for path in sorted(glob.glob(os.path.join(base, pat))):
                try:
                    if H.reg_line(H.read_head(path))[1]:
                        out.append({"folder": os.path.dirname(path), "path": path, "local": True})
                except OSError:
                    pass
    return out


def name_of(hit, text):
    m = re.search(r"^# (.+)$", text, re.M)
    if m:
        name = re.sub(r"\s*[:—-]\s*orchestrator ledger\s*$", "", m.group(1).strip(), flags=re.I)
        if name:
            return name[:40]
    folder = hit["folder"]
    return os.path.basename(os.path.dirname(os.path.dirname(folder)) if hit["local"] else folder)


def minutes_past(label, now):
    h, m = map(int, re.search(r"(\d{1,2}):(\d{2})", label).groups())
    lt = time.localtime(now)
    return (lt.tm_hour * 60 + lt.tm_min - (h * 60 + m)) % 1440


def needs_items(text):
    out = []
    for line in H.needs_section(text).splitlines():
        m = re.match(r"(?:[-*+]|\d+[.)])\s+(.+)", line)
        if m and not H.CLOSED_TAG.search(m.group(1)):
            out.append(m.group(1).strip())
    return out


def since_ts(item, now):
    """Start time a "Needs you" item states ("since 16 Dec 11:35"), or None. A date with no
    time counts from midnight, except today's (then the watchdog's first sighting counts)."""
    m = SINCE.search(item)
    if not m or m.group(2).lower()[:3] not in MONTHS:
        return None
    day, mon = int(m.group(1)), MONTHS[m.group(2).lower()[:3]]
    lt = time.localtime(now)
    if not m.group(3) and (day, mon) == (lt.tm_mday, lt.tm_mon):
        return None
    hh, mm = (int(m.group(3)), int(m.group(4))) if m.group(3) else (0, 0)
    try:
        ts = time.mktime((lt.tm_year, mon, day, hh, mm, 0, 0, 0, -1))
        if ts > now + 86400:  # "since 30 Dec" read in January
            ts = time.mktime((lt.tm_year - 1, mon, day, hh, mm, 0, 0, 0, -1))
    except (OverflowError, ValueError):
        return None
    return ts


def notify(title, message, sound=False):
    if os.environ.get("ORCH_WATCHDOG_NOTIFY") == "print":
        print(f"NOTIFY | {title} | {message} | sound={'yes' if sound else 'no'}")
        return True
    q = lambda s: '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'
    script = f"display notification {q(message)} with title {q(title)}" + (' sound name "Glass"' if sound else "")
    try:
        return subprocess.run(["/usr/bin/osascript", "-e", script], capture_output=True, timeout=20).returncode == 0
    except Exception:
        return False


def load_state():
    try:
        with open(STATE, encoding="utf-8") as fh:
            st = json.load(fh)
        if isinstance(st, dict):
            return {k: dict(st.get(k) or {}) for k in ("late", "needs_seen", "needs_told")}
    except (OSError, ValueError):
        pass
    return {"late": {}, "needs_seen": {}, "needs_told": {}}


def trim_log():
    try:
        if os.path.getsize(LOG) > LOG_MAX:
            with open(LOG, encoding="utf-8", errors="replace") as fh:
                fh.seek(os.path.getsize(LOG) - LOG_MAX // 2)
                tail = fh.read()
            H.write(LOG, tail[tail.find("\n") + 1:])
    except OSError:
        pass


def run(now):
    H.NOW = now  # overdue() reads the hook's clock
    os.makedirs(WORK, exist_ok=True)
    state = load_state()
    found, late_new, needs_new, errors = 0, 0, [], []
    seen_needs = set()
    for hit in ledgers():
        try:
            text = H.read(hit["path"])
        except (OSError, ValueError) as exc:
            errors.append(f"{H.short(hit['path'])}: {exc.__class__.__name__}")
            continue
        found += 1
        try:
            name = name_of(hit, text)
            for title, label in H.overdue(text):
                mins = minutes_past(label, now)
                day = time.strftime("%Y-%m-%d", time.localtime(now - mins * 60))
                key = f"{hit['path']}|{title}|{label}|{day}"
                if key in state["late"]:
                    continue
                state["late"][key] = now
                late_new += 1
                notify("Orchestrator watchdog", f"{name}: {title} {mins} min late", sound=mins >= LOUD_MIN)
                line = (f"WATCHDOG (automatic, not the user) {time.strftime('%H:%M', time.localtime(now))}: "
                        f"OVERDUE {title} ({label}), {mins} min late; the user was notified. Look now "
                        "(list_events or its files): answer its question or stop it and finish from what it wrote.")
                folder = H.alert_folder(hit)
                os.makedirs(folder, exist_ok=True)
                H.save_message(folder, line, prompt_id=H.WATCH_TAG, session_id=H.WATCH_TAG)
            for item in needs_items(text):
                key = f"{hit['path']}|{' '.join(item.split())[:100]}"
                seen_needs.add(key)
                start = since_ts(item, now)
                if start is None:
                    start = state["needs_seen"].setdefault(key, now)
                if key not in state["needs_told"] and now - start >= NEEDS_HOURS * 3600:
                    state["needs_told"][key] = now
                    needs_new.append(f"{name}: {item[:60]}")
        except Exception as exc:  # one damaged ledger never stops the others
            errors.append(f"{H.short(hit['path'])}: {exc.__class__.__name__}: {exc}"[:200])
    if needs_new:
        more = f" (+{len(needs_new) - 1} more)" if len(needs_new) > 1 else ""
        notify("Needs you for 2 h+", needs_new[0] + more)
    cutoff = now - KEEP_STATE_DAYS * 86400
    state["late"] = {k: t for k, t in state["late"].items() if t >= cutoff}
    state["needs_seen"] = {k: t for k, t in state["needs_seen"].items() if k in seen_needs}
    state["needs_told"] = {k: t for k, t in state["needs_told"].items() if k in seen_needs}
    H.write(STATE, json.dumps(state, indent=1), 0o600)
    trim_log()
    stamp = time.strftime("%Y-%m-%d %H:%M", time.localtime(now))
    print(f"{stamp} {found} ledgers, {late_new} new late, {len(needs_new)} new needs-you"
          + (f"; errors: {'; '.join(errors)}" if errors else ""))
    return 0


def main():
    now = float(os.environ.get("ORCH_TEST_NOW") or time.time())
    try:
        return run(now)
    except Exception as exc:
        print(f"{time.strftime('%Y-%m-%d %H:%M')} watchdog error: {exc.__class__.__name__}: {exc}")
        return 0


if __name__ == "__main__":
    sys.exit(main())
