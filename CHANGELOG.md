# Changelog

## 1.3.0 (2026-12-22)

First public version.

- Personal preferences live in one optional file, `~/.claude/orchestrators/profile.md`.
- New ledgers say "Needs you". Older ledgers with "Needs <name>" keep working unchanged.
- Helpers use the session's own model unless your profile names one.
- The connector log, helper rules in all app sessions and the project ledger hint are off unless your profile turns them on.
- After `/clear` or a resume, a session is attached to a ledger only when there is no doubt which one.
- The hooks stay silent without `python3`, and on computers that have no orchestrator.
- The stall watchdog is opt-in, with setup steps in the playbook.
