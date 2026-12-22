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

"$py" -I "$(dirname "$0")/../skills/orchestrator/scripts/ledger-hook.py" "$1" 2>/dev/null
exit 0
