#!/bin/sh
# Runs one ledger hook. Every way this can go wrong ends in silence and exit 0.
# It does nothing until an orchestrator exists on this computer or in this project.
[ -d "${ORCH_HOME:-$HOME/.claude/orchestrators}" ] || [ -f docs/dev/ledger.md ] ||
  [ -f "${CLAUDE_PROJECT_DIR:-.}/docs/dev/ledger.md" ] || exit 0

py=$(command -v python3) || exit 0
# A Mac without the Command Line Tools has a python3 that only opens an install window: skip it.
if [ "$py" = /usr/bin/python3 ] && [ "$(uname)" = Darwin ]; then
  xcode-select -p >/dev/null 2>&1 || exit 0
fi

hook="$(dirname "$0")/../skills/orchestrator/scripts/ledger-hook.py"

# The wake-up is the one hook that may end with a code: 2, with its text on stderr, wakes the lead.
# The script says so with 42; 1 and 2 are also what Python ends with when something is broken.
if [ "$1" = wait ]; then
  text=$("$py" -I "$hook" wait "$PPID" 2>/dev/null)
  [ $? -eq 42 ] && [ -n "$text" ] || exit 0
  printf '%s\n' "$text" >&2
  exit 2
fi

"$py" -I "$hook" "$1" 2>/dev/null
exit 0
