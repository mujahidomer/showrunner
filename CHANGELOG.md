# Changelog

## 1.8.0 (2026-12-25)

- **Updates reach open chats without a restart.** The desktop app already loads a plugin update into chats that are open; only the rules Claude had read stayed old. Now an open orchestrator gets one line on your next message and loads the new rules by itself. You do nothing and see no extra message about it.
- It says so once per update, and only when the rules changed. Orchestrators from before this version are told once too.
- Correction: earlier entries say to start a new session after updating. In the desktop app that is not needed. In a terminal session, run `/reload-plugins`.

## 1.7.0 (2026-12-25)

- **Independent changes run side by side.** Fire off several at once, and each independent one gets its own builder instead of a place in one builder's queue.
- **No silent queue.** When a second builder can't start, Claude tells you in the same turn: what waits, why, and what would fix it. It then uses the next way that works: a sub-session, a background helper in its own worktree, or helpers on separate files.
- **No git in the folder?** Claude asks once, before the first build, for a yes to a local git repo: on your computer only, with secrets and personal data left out before the first commit.
- **One simulator is no longer a reason for one builder.** Only the really shared thing (a build, a simulator or test phone, a staging server) goes one at a time. Code is written side by side, and the shortest finished change is tested first.
- **A reminder that doesn't depend on Claude's memory.** With 3 or more open asks and one builder working, the message hook prints one line: start a second builder, or write why not. It comes again only when the number rises, and not at all once a reason is written. It counts what is in the ledger, so it can also count asks that depend on each other.
- **What's running page:** when 3 or more lines of one job stand under Now, Claude gets one note to move the finished ones to Waiting and give the independent ones a second builder. A line can have its own finish time (`expect`), and a job can show how many helpers it runs (`helpers`). A page you already have gets the new version once, with the same link and data; a page someone changed by hand is left alone.
- Claude names background helpers in its status lines, not only sessions.
- A new orchestrator that was started from another chat tells you once that the app may refuse sub-sessions while you are on your phone, and how to avoid it (macOS).
- Start a new session after updating, so the new hooks are loaded.

## 1.6.0 (2026-12-23)

- **A new chat finds the old session by itself.** Type your request in a new chat, in any folder. Claude looks for the earlier session that owns that work, archived ones too, reopens it, sends it your words and tells you where it went. Two could match: it asks which. Nothing matches: it does the work in the new chat and doesn't mention the search.
- **Your request doesn't get lost.** Claude checks that the old session really started. If it didn't, Claude saves the request in that orchestrator's inbox (new command `ledger-hook.py pass-on`), keeps the new chat and tells you the one thing to do. It never changes a session's permission mode.
- The new chat is archived only after the old session is working, and only on your yes, or with `Archive new chats after hand-over: yes` in your profile.
- On by default once you have an orchestrator, in the Claude desktop app only. `Find earlier sessions: off` in your profile turns it off.
- For this the prompt hook now prints one line on the first message of a new chat that is not an orchestrator. It stays silent in chats started by another session or a schedule, in headless runs, in resumed chats, after a slash command, and when you name an orchestrator or ask for a new chat.
- An orchestrator that sends a request to another one now also checks that it arrived.
- Start a new session after updating, so the new hooks are loaded.

## 1.5.1 (2026-12-23)

- **A small fix gets one check round, 15 minutes at most.** When the time is up, or the fault is still there after one correction, Claude tells you what works, what doesn't and what comes next, and starts no new round. Payments, sign-in and customer data can get more.
- **A check of a fix starts from your words and screenshot.** The helper first makes the fault happen on the same kind of device and size, then shows it gone. If it can't make it happen, it says "could not reproduce" instead of reporting a pass.
- **Fewer "hand this to a helper" reminders.** They come at 5, 10 and 20 hands-on calls in a turn, not on every call from the 10th. Each is one line and names what to hand over, for example "browser steps (6), test runs (3)".
- **Your questions don't get lost.** A question Claude can't answer at once goes in the ledger as `[question]`. You get the answer the same day, or are told when it will come. On the first message of a new day, the hook names the ones still open. It sees only questions Claude tagged.
- Start a new session after updating, so the new hooks are loaded.

## 1.5.0 (2026-12-23)

- **One picture before a layout is built.** A layout you describe, or show by pointing at another page, comes back as one quick picture first. It is built once you say it's right. Text, a single value, fixes and small tweaks are still built at once.
- **Fewer status updates.** Claude writes to you and to the What's running page when a job starts, ends or needs you, or when something on the page would be wrong. No rewording of lines that are still true.
- **A stalled helper wakes Claude by itself**, once, 10 minutes after its expected time. Before, you only got a notification. With the lid closed nothing runs; Claude is woken within about half a minute of the computer waking. Needs Claude Code 2.1.70 or later, on macOS or Linux.
- **Claude's own ideas are marked "not asked for"** before they are drawn, and are built only on your yes.
- **Every link says "practice" or "live"**, so a test page is never mistaken for the real one.
- The page check asks about a session row only when the row is new or its status changed.
- What's running page: old lines no longer stay beside new ones about the same work. When a message changes a piece of work, Claude reads every open line first, updates, folds or deletes those about the same subject, then adds at most one new line.
- When Claude adds a plan line or gives one a new title, the tool hook names the other open lines at once, with their age from a day on, so old ones go while the turn still runs. It costs no extra turn.
- If a new line and an old one still share a telling word at the end of the reply, the hook asks Claude once to look at the old one. Each pair is named once, ever. It compares words, so it can miss a match or name a line that is fine.
- For this the hook keeps a copy of the page's plan beside the ledger (`.plan-copy.json`), on this computer only.
- Hands-on calls sent at the same moment are now all counted.
- Start a new session after updating, so the new hooks are loaded.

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
