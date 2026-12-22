# Changelog

## 1.4.3 (2026-12-22)

- Two copies of the plugin loaded in one session no longer double anything: each tool reminder prints once and each hands-on call counts once.
- A connector you just switched on or off stays that way in the connector log when a status answer in the same turn still shows the old state. A later change in the app still gets through.
- Hand-over: the new session goes into its sidebar group when your profile lists groups. New ledgers have an optional Sidebar group field.
- The merge ask carries the checker's 1-2 key pictures.
- More ways to ask where things stand are recognised: "what did you build", "it's been 45 min", "I need it in the next minute", or just "make it fast".
- Start a new session after updating, so the new hooks are loaded.

## 1.4.2 (2026-12-22)

- Changed for profiles with `Track connectors: yes`: connectors are now off until a task needs one. The orchestrator itself switches off, for your whole account, those no session on this computer used in 2 hours (before: a list after 24 hours, switched off only on your yes). It says which. Name any to leave alone in `Keep connectors on:`, or remove the line to go back to asking. Without that line nothing is logged or switched off.
- The reminder also comes on a message, at most once per 2 hours, not only at start. A connector that was just switched on gets its 2 hours first.
- Slack is no longer always kept on. To keep it, add `Keep connectors on: Slack` to the profile.
- New command `ledger-hook.py connectors [name]`: whether another session used it in the last 2 hours, and when each server was last used.
- A new orchestrator looks once at the plugin and local servers that load, and proposes hiding duplicates and unused ones. Hiding needs your yes.
- What's running page: when something is settled, finished rows it makes untrue are corrected too.

## 1.4.1 (2026-12-22)

- The What's running page now opens by itself beside the chat every time you invoke the skill, so you see at once that the orchestrator is running. Where Claude can't open it (a phone or a terminal), you get the link in the first line.
- Invoking the skill on an orchestrator that has no page yet makes one. `What's running page: off` in your profile still turns it off.

## 1.4.0 (2026-12-22)

New: the What's running page.

- Each new orchestrator makes one private page in your claude.ai account that shows what is running, waiting (and what needs you), next and done today, in your own time zone. Existing orchestrators get one only when you ask.
- On by default. `What's running page: off` in your profile turns it off. Without Claude's artifact tools the orchestrator says so once and works as before.
- The page's link stays in the ledger, so a compaction, a resume or a hand-over keeps the same page.
- New hook at the end of a reply: if a job on the page changed and its plan line didn't, it asks Claude once to fix that. It does nothing in any other case.
- The tool hook also reminds Claude to add a new job to the page, and warns when a step's time is more than 5 minutes off.
- Helpers write their steps to the page; the brief template has the line for it.
- Start a new session after updating, so the new hook is loaded.

## 1.3.0 (2026-12-22)

First public version.

- Personal preferences live in one optional file, `~/.claude/orchestrators/profile.md`.
- New ledgers say "Needs you". Older ledgers with "Needs <name>" keep working unchanged.
- Helpers use the session's own model unless your profile names one.
- The connector log, helper rules in all app sessions and the project ledger hint are off unless your profile turns them on.
- After `/clear` or a resume, a session is attached to a ledger only when there is no doubt which one.
- The hooks stay silent without `python3`, and on computers that have no orchestrator.
- The stall watchdog is opt-in, with setup steps in the playbook.
