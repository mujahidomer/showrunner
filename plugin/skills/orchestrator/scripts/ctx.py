#!/usr/bin/env python3
"""Say how full a Claude Code session's context is. Informational only.

Usage: python3 -I ctx.py [session-uuid]
Defaults to this session ($CLAUDE_CODE_SESSION_ID). Reads only local transcript
files. In the desktop app prefer the get_usage tool: it reports the real
window and where auto-compact starts.

Auto-compact starts about 33,000 tokens below the window. The window is
CLAUDE_CODE_AUTO_COMPACT_WINDOW when set (100000 or more; 260k and 1M work),
else 400,000, the default on a 1M-context model. Compaction is fine: the
orchestrator stays in the same session and the ledger carries its memory,
so this script gives no hand-over advice.
"""
import glob
import json
import os
import re
import sys

COMPACT_GAP = 33_000
DEFAULT_WINDOW = 400_000
TAIL = 2 * 1024 * 1024


def tokens(raw):
    m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*([kKmM]?)\s*", str(raw or ""))
    if not m:
        return None
    return int(float(m.group(1)) * {"": 1, "k": 1_000, "m": 1_000_000}[m.group(2).lower()])


def main():
    args = sys.argv[1:]
    sid = (args[0] if args else os.environ.get("CLAUDE_CODE_SESSION_ID", "")).strip()
    if not sid:
        sys.exit("usage: ctx.py [session-uuid]")
    files = glob.glob(os.path.expanduser(f"~/.claude/projects/*/{sid}.jsonl"))
    if not files:
        sys.exit(json.dumps({"error": "transcript not found", "session": sid}))
    last = None
    path = max(files, key=os.path.getmtime)
    size = os.path.getsize(path)
    for start in ((max(size - TAIL, 0), 0) if size > TAIL else (0,)):
        # a long transcript: the last usage is near the end, so read only the tail first
        with open(path, "rb") as fh:
            fh.seek(start)
            data = fh.read().decode("utf-8", "ignore")
        for line in data.splitlines():
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if not isinstance(d, dict):
                continue
            m = d.get("message") or {}
            if (d.get("type") == "assistant" and not d.get("isSidechain")
                    and isinstance(m, dict) and m.get("usage")):
                last = m["usage"]
        if last:
            break
    if not last:
        sys.exit(json.dumps({"error": "no usage yet", "session": sid}))
    ctx = (last.get("input_tokens", 0) + last.get("cache_read_input_tokens", 0)
           + last.get("cache_creation_input_tokens", 0))
    window = tokens(os.environ.get("CLAUDE_CODE_AUTO_COMPACT_WINDOW"))
    source = "CLAUDE_CODE_AUTO_COMPACT_WINDOW"
    if not window or window < 100_000:
        window, source = DEFAULT_WINDOW, "default (auto on a 1M-context model)"
    compact_at = window - COMPACT_GAP
    print(json.dumps({
        "context_tokens": ctx,
        "window": window,
        "window_source": source,
        "compaction_at": compact_at,
        "tokens_to_compaction": max(compact_at - ctx, 0),
        "percent_of_window": round(100 * ctx / window),
        "note": "informational: compaction is fine, keep working in this session",
    }))


if __name__ == "__main__":
    main()
