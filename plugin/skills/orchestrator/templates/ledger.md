<!-- orchestrator-sessions: {{SESSION}} -->
# {{TITLE}}

Orchestrator ledger. Rules: the `orchestrator` skill (its `SKILL.md`). Short: about one page (4 KB), 30 KB is only a safety cap. Updated once at the end of a turn, only when something changed. The user's full words are in `inbox.md`; the word-for-word source of each ask (exact words, meeting quotes, picture paths) in `sources.md`, reprinted after compaction; paths and how-tos in `notes.md`; finished items in `archive.md` (all next to this file). The hook moves [done] asks, [review] asks older than 24 h and Decisions beyond the last 10 to `archive.md` by itself.

## Setup
- Status: active · Started: {{DATE}} · Pruned: {{DATE}}
- Orchestrator sessions: {{ORCH_LINK}}
- Project folder: {{CWD}} · Sidebar group: <only if the profile lists groups> · Connectors: <none yet>
- What's running page: <none yet; when made: link · slug: uuid (playbook *What's running page*)>
- One at a time: <only what is really shared: one build, one simulator, one staging server; else delete this line. Code is still written side by side>
- Notes (paths, how-tos, read when needed): notes.md next to this file

## Goal
<What "finished" means for this piece, in 1–2 lines.>

## Asks
<!-- One line per ask, at most ~200 characters: - **Short title (date asked):** [tag] where it stands · pic: /abs/path.png. Tags: [todo], [working], [needs you], [question], [review], [done]. [question] = the user asked something not answered yet: answer it the same day, or tell them when and write [question YYYY-MM-DD]. The full words stay in inbox.md. [review] = the user has seen the checked result; it becomes [done] when they reply about it or move on without objecting, and the hook closes it after 24 h. Only the user parks or drops one. -->

## Now

## Next

## Needs you
<!-- One line per open decision: the question · options, recommended first · pic: /abs/path.png · meanwhile: what carries on · since when. -->

## Sessions
<!-- [name](#<session id>) · branch or PR · status. A working helper: · working · expect HH:MM (start + its brief's Expected); the hook flags it OVERDUE 10 min after that. Never the time box. Background helpers too: name (helper). 3 or more open asks on one builder: start a second one, or add why not to its line: · one builder: <why>. -->

## Decisions
<!-- Dated, one line each, newest at the bottom. The hook keeps the last 10 and moves older ones to archive.md. The full record lives in the project's decision doc, if it has one. -->
