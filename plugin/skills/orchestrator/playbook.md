# Playbook: situations that come up now and then

Read the matching section before you start one of these. The every-turn rules are in `SKILL.md`. The user's profile and a project's own docs win where they say more.

## Start a new orchestrator

1. Route first (`SKILL.md` *Session routing*). If an orchestrator or session for this piece exists, continue there and stop.
2. Pick a slug `<project>-<piece>` (e.g. `shop-checkout`) and a title `<Piece> orchestrator`; `set_session_title` on `self` if you have that tool.
3. `python3 -I $S/scripts/ledger-hook.py init <slug> "<Piece>"` creates `ledger.md`, `notes.md`, `sources.md` and `archive.md` and registers this session, so the ledger is still found after `/clear` or a resume. It also prints the profile, if there is one. One session runs one ledger; `--move` switches it. Two lines it may add need you: `STARTED FROM ANOTHER SESSION` (tell the user once, in one line, that sub-sessions may be refused while they are on their phone, and that opening this chat themselves avoids it) and `NO GIT` (next step). It reads the first from the app's own record, on macOS only; if you know by other means that another session started this one, say it too.
4. Code will be written: check for git before the first build brief (`git -C <project folder> rev-parse`). None: ask for the local repo now (*Working side by side*, step 3), not when the second ask arrives.
5. If the profile lists sidebar groups, `move_sessions` with `["self"]` into the one it names for this work and note it in the ledger's Setup. Otherwise leave the session where it is.
6. One look at the plugin and local servers that load here (`session_connectors_status` if you have it, the rows that aren't connectors). One with a claude.ai twin: use the twin and propose hiding the local copy. With `Track connectors: yes`, one unused for 30 days (`ledger-hook.py connectors` prints last use and since when it logs; a younger log proves nothing): propose hiding it here. One ask for all; on a yes add `{"serverName": "<name>"}` to `deniedMcpServers` in the project's `.claude/settings.json`. It works from the next new chat.
7. Make its What's running page (next section, *Make the page*), open it beside the chat before you start the work and give the user the link once, unless the profile turns it off or this session has no artifact tools.
8. Start the work. Fill in Goal, Setup and Asks (one short line each) in the end-of-turn edit, then say in at most 3 lines: the ledger path and the first thing started.
9. Not in the project's root folder (project settings and agents load only from the root)? Carry on, and brief helpers with the root path.
10. Compaction is fine: the ledger carries the memory. A working session that keeps compacting: tell the user.

## What's running page

One private page per orchestrator that shows the user what is running, waiting, next and done today, from `$S/templates/whats-running.html`. The page refreshes itself every 15 s from its own database: you only write documents. Publish it again only to give an existing page a newer template (*A newer template* below). It shows every time in the viewer's own time zone.

**Whether to make one.** The ledger's Setup line is the only source: `- What's running page: <link> · slug: <uuid>`. If it is there, use it and never make another (after a compaction, a resume, a hand-over; the start hook prints it even when Setup is cut). New orchestrator: make it. The user invokes the skill on an older ledger without the line: make it, no question. A compaction or a restart by itself is not an invocation: use the line, make and open nothing.
- `What's running page: off` in the profile: don't make one, don't write to one, don't mention it. The hooks are silent about it too.
- No `mcp__claude-artifacts__*` tools in this session (a terminal, some plans; `ToolSearch` finds none): say so in one line, put `none (no artifact tools here)` on the Setup line in place of the placeholder, and carry on. Never bring it up again in that session. If the line already names a page, leave the line as it is and skip the writes.
- A step below fails twice: carry on without the page and say so in one line.

**Make the page** (this order):
1. Load the tools: `ToolSearch` `select:mcp__claude-artifacts__guide,mcp__claude-artifacts__publish_files,mcp__claude-artifacts__declare_capabilities,mcp__claude-artifacts__db_write,mcp__claude-artifacts__db_list`. Call `guide` once with `intent: "other"`, if you haven't in this session.
2. Bash: `mkdir -p <scratchpad>/whats-running-page && cp "$S/templates/whats-running.html" <scratchpad>/whats-running-page/`, then `Read` that copy. The copy is needed: `publish_files` refuses a path inside the installed plugin folder ("only files this session is allowed to read can be attached"). No scratchpad: any temporary folder this session may read.
3. `publish_files` with `files: [{"as": "index.html", "path": "<scratchpad>/whats-running-page/whats-running.html"}]`, `title: "What's running"`, `icon: "list"`, no `slug` (that makes a new page, private to the user). Keep `slug`, `url` and `version` from the answer.
4. `declare_capabilities` with that `slug`, `base_version: <version>`, `capabilities: {"db": {"rules": [{"path": "", "read": "view", "write": "admin"}]}}`. Without it the page has no database. Its note about a missing cover picture: ignore it.
5. At once, not at the end of the turn, put the line in the ledger's Setup in place of the placeholder: `- What's running page: <url> · slug: <slug> · template <plugin version>`. The hooks read only this line.
6. Open it (*Show the page*), then the first `db_write`: the first plan items and rows. They appear on the open page within 15 s. Give the user the link once.

**A newer template.** Once, the first time you write to an existing page after the plugin was updated: the Setup line has no `template <version>`, or an older one than the plugin's (`.claude-plugin/plugin.json`). Same link, same data; the new fields are optional, so no `db_write` is needed.
1. Load `list_files`, `read_declaration`, `publish_files` and `declare_capabilities` (`mcp__claude-artifacts__*`, `ToolSearch`). `list_files` with the slug: note `version` and the `sha256` of `index.html`. Bash: `shasum -a 256 "$S/templates/whats-running.html"`.
   - The same hash: already new, go to step 5.
   - `b82a0a4c6f82da77debe851d14661ab7e1d96b3dfc53f82c2287f9394308b891` (the template of 1.4.0 to 1.6.0): replace it.
   - Anything else: the page was customised. Leave it, tell the user once, go to step 5.
2. `read_declaration`: note `read` and `capabilities`.
3. Copy the template and Read the copy (*Make the page*, step 2). `publish_files` with the `slug`, `base_version: <version>` and `files: [{"as": "index.html", "path": "<the copy>"}]`; `read` is not `owner`: also `shared_live: <read>` and, when `public`, `artifact_title`. A shared page needs the user's yes first. Never leave out `slug`: that makes a second page.
4. The answer must show the same slug and still list `db`. Missing: `declare_capabilities` with the new version and the settings from step 2. A conflict: start again at step 1.
5. Write `· template <plugin version>` at the end of the Setup line, so you don't check again. Never delete and remake the page: the link and the data would be lost.

**Show the page.** Every time the user invokes the skill, on a new or an existing orchestrator, so they see at once that it is running: load `mcp__ccd_view__show_pane` with `ToolSearch` and call it with `pane: "artifact"`. That pane holds only what this session published. If another session made the page, or this session published other pages too, also put the link in your first line, so they open the right one. No such tool, or its answer says the session isn't open in a window (phone, terminal): the link alone, first line. Once per invocation; never reopen it because the user closed it.

**What is in it** (`db_write` to the slug; times are this computer's local time with its offset, from `date +%Y-%m-%dT%H:%M:%S%z`):
- `plan/<nn>`: `{n, text, now, status, job, expect, done_at}`. `text` = title of 2 to 4 words, `now` = one short line, `job` = its row's id. `expect` = this item's own finish time, in the same form as the row's; it wins over the row's and shows only while the item is `working`. Set it whenever the item ends at another time than its job. Now lines without their own show the job's time once, together. `status`: `working` (Now), `needs` (Waiting, "Needs you"), `waiting` or `blocked` (Waiting), `todo` (Next), `done` with `done_at` (Done today).
- `sessions/<id>`: `{kind: helper|session, name, state, doing, expect, updated_at, waiting_for, helpers}`. `helpers` = how many helpers that job runs itself right now, a whole number, not text (`3`, never `"3"`); 0 or no field when none. It shows once per job, only while `state` is `working`. Ids: `helper_<name>` for a subagent or background job, `local_<first 8>` for a session. `state`: `working`, `waiting`, `needs_you`, `blocked`, `done`. A row whose plan item is `needs` stays `waiting`: `needs_you` is only for a row with no plan item, or the job shows twice.
- `steps/<job>_<nn>`: `{job, text, status: working|done|failed, at}`.
- A document that exists needs `ifVersion` (from `db_list`), or the whole call is refused. Put the row and its plan item in one call; one call at a time. Change a row with `merge`, not `set`: `set` wipes the fields you leave out, `helpers` too.
- **Who writes what:** a job writes its own `steps/*` and, if it runs helpers of its own, the one field `helpers` on its own row, each time the number changes. All else on the row, and the plan, is yours. That write raises the row's version: when yours is refused, `db_list` `sessions` and send it again.

**Old lines first.** When a message changes a piece of work, read every open line before you write (`db_list` `plan`). Update, fold or delete each one about the same subject, then add at most one new line. Finished text inside a line counts too: a line that says something is still open after it was settled is an old line. Example: the user says "hand the reports to Sam" and "Reports: 12 fixes" is waiting. Change that line to the handover; don't add "Handover to Sam" beside it.

**The 9 rules**
1. Row and plan item go up in the same turn the job starts, subagents and background jobs too.
2. Row and plan item change together, when the state changes: a job starts, ends (reported, failed, stalled, merged, live), or starts or stops needing the user. Also when a line would be wrong: a time that slips over 10 min, work that changed. One `db_write` per turn with everything in it. A line that is still true stays as it is: no rewording, no "still running". The helpers' own steps show the progress. When an ask closes, reread the finished rows too and fix any it makes untrue (a done "Party plan" kept saying "only the name line is open" after the name was picked).
3. Now holds only work that is really running. A finished job that waits (a yes, a merge, a phone test) moves to Waiting and says for what.
4. Run `date` before every time you write. Never guess one.
5. Every helper's brief carries the step rule (`$S/templates/brief.md`, *Status page*) with this page's slug.
6. When a helper reports, write the steps it skipped and the next state at once.
7. The page takes the live line and "No update for…" from the job's own newest step, so missing steps make a running job look dead.
8. Plain words the user understands. A `needs` line says what they do and what it gives them. No commit hashes, jargon or bare PR numbers.
9. Work moved to another session leaves this page: close its row and plan item here.

**Helpers must be seen.** Every background helper of yours has its own row and plan item, and is named as a helper in your status lines, beside the sessions. The user can't see helpers any other way, and one session in the sidebar looks like one worker.

**What the hooks do.** After `Agent` or `start_session`: a reminder with the slug (once only, until this session has written to the page). After a `db_write` to this page: a warning when a row is new or has a new `state` without a plan item, or when a step's time is over 5 minutes off (it gives the real time). When 3 or more plan items of one `job` are `working`: a note, once per job until the count rises. Move the finished ones that only wait to Waiting and say for what; give independent ones a second builder. After a new plan item or a new title: a note that names the other open lines; update, fold or delete the ones about the same work right then, in the same turn. End of the turn: held once if a row is new or has a new `state` and no plan item changed, or if an open line you didn't touch shares a telling word with a new one (each pair once, ever; a line that is still true stays as it is). The hook knows only the lines it saw in your own `db_list` and `db_write` calls, so `db_list` `plan` once after a start or resume. Rewriting only a row's other words (`doing`, `updated_at`) is never asked about. A subagent's own writes only get the time check. A session keeps the hooks it started with.

## Working side by side

Independent asks each get their own builder at once. Several asks belong to one builder only when they touch the same files or need each other's result.

**Ways to start a second builder**, in this order; the first that works:
1. A sub-session with its own worktree (`start_session`, `use_worktree: true`).
2. `start_session` refused, for whatever reason: a background subagent in its own worktree (`Agent` with `isolation: "worktree"`, `run_in_background: true`). Example of a refusal: "The user is working over Remote Control, and this session was started by another session or forked from one, so it can't start sessions that way." Read what the refusal says and tell the user the fix: here, opening this chat themselves. Don't ask another session to start it for you.
3. No git, so no worktrees: ask the user once for a yes to a local git repo: on this computer only, no remote. On the yes: write `.gitignore` first (secrets and `.env` files, personal data, build output, dependencies), read `git status --short` after `git add -A` to see that none of it is in, then make the first commit, at a moment when no builder is halfway through a file. Until the yes, builders may work side by side only on separate files: name each one's files in its brief. Asks that share a file wait for each other; say which.

**Say it the same turn.** When a second builder can't start, tell the user what is waiting, why, the fix and what you do meanwhile. Example: "3 changes wait for the first one: this folder has no git, so two builders would overwrite each other. OK to make a local git repo here? Meanwhile the two that touch other files have started." A queue the user finds out about by asking is a fault.

**The bottleneck.** Only what is really shared goes one at a time: one build, one simulator or test phone, one staging server. Put it in the ledger's Setup: `- One at a time: <what>`. It is no reason for one builder: code is written side by side.
- Builders stop at "written and type-checked" and report. They don't start the shared thing themselves; you hand out the turns.
- The shortest finished work goes first. Finished changes that belong together are tested in one round.
- It is never idle while something finished waits, and a long unfinished job never holds it: that job gives it up until it has something to test.
- More sessions wouldn't help (everything left waits for the one simulator, or touches one file, or the computer's memory is full)? Say so honestly, with what would help.

**The hook line `ONE BUILDER`** comes with a message when 3 or more asks are open and one builder works: once, and again only when the count rises. It counts the open asks except `[needs you]` and `[question]`, and the Sessions lines on `working` except checkers, researchers and designers. It can't see which asks depend on each other or aren't builds. Start a second builder, or tell the user why not and write the reason on the builder's Sessions line: `· one builder: all three edit the checkout form`. With a reason there it stays quiet; remove the reason when it stops being true.

**The same complaint a second time** (slow, one session, no news) means the cause is still there. Fix the cause in that turn, then say what you changed. Don't explain it again.

## The profile

`~/.claude/orchestrators/profile.md` is one optional text file the user owns. The plugin never creates or changes it by itself; an example is in `$S/templates/profile.md`. Offer to write one only when the user states a lasting preference.

- Free text: name to use, tone, sidebar groups, connector preferences, helper model, standing permissions. Keep it under about 2,000 characters; the start hook prints it after every compaction.
- `## For helpers`: at most 800 characters, given to every helper.
- `What's running page: off`: no page for new orchestrators, and the hooks say nothing about an existing one. Without this line the page is on.
- `Find earlier sessions: off`: a new chat no longer gets the line that sends Claude looking for the session that owns the work (`$S/first-message.md`). Without this line it is on. `Archive new chats after hand-over: yes` lets Claude archive that chat without asking, once the old session is working.
- `Track connectors: yes`: the hooks log connector use, and the orchestrator switches off, for the whole account, connectors no session on this computer used in 2 h. `Keep connectors on: A, B` are left alone.
- Other lines the hooks read, all off unless present: `Helper rules in all app sessions: yes`, `Project ledger hint: yes`, `Watch folders: ~/code`. The comment at the top of `scripts/ledger-hook.py` explains each.

## Building: with a board or straight away

- When to draw and when to build at once: `SKILL.md` rule 4. The picture for a described layout is quick: one state, at the width the user works at, on a copy of the real page, ready in 5 to 10 minutes, no board, no options, no separate checker. "Like page X" gets one too: it shows which part of X you understood. Example: "show a guest's details at the side, like on the gifts page" can be a narrow column or a wide panel over the page. One picture settles it; a wrong build costs an hour. Say in the same message what you are already building meanwhile.
- No picture for text, one value, a fix or a tweak that moves nothing: a design round there wastes the user's time.
- A picture must not promise what the build won't do: if a map, chart or list in it will be a still image or made-up data in the real thing, say so beside it.
- **Your own ideas** (from research, from another product, or "this page usually has…"): before they are drawn, one line per idea in the message that starts the work: "Not asked for: a seating plan. Want it?". Draw it apart or tag it in the picture ("not asked for", outside the screen itself), never mixed in as if it had been requested. No answer means no: leave it out and keep building the rest.
- Building from a mock: build from the mock straight away. Afterwards, save a numbered list of every difference from the live page, on every screen, and show the top 5 that change what the user sees with a link to the full list, so they can say which to change back; nothing waits on them. Never swap production copy silently: that list is how it stays visible.
- After a board round, save the pick as the approved reference before the build starts, in the project's approved folder, so the checker has something to compare with.
- The brief lists the picks as "do NOT change". Reject a report that says it folded, moved or merged a pick.
- Build on real replies and real data, on a copy. Never guess a data shape.

## Design rounds

- Ideas nobody asked for: *Building*, "Your own ideas". Start a redesign from references (live sites, whatever reference tools the user has) and cite the links. Draw one recommended version. A redesign needs a real layout idea, not only restyled spacing. When options are asked for: distinct layout directions, 3 unless a number is given, at most 5.
- Evolve the current design, don't replace it. A rejected version is changed from the user's words; never answer a rejection with a new board of options.
- When there are options: the same question in the same scene, drawn as parts that can be swapped, because people mix them.
- A page review covers every section, not only the hero.
- Publish each round to the project's design home (its canvas or design file), if it has one, newest round first, earlier rounds kept. If that home is shared with other people, republishing it needs the user's yes. The PNG in the chat is the preview they decide from.
- After many rounds, offer one consolidated set.
- Print and packaging: render PNGs at true size, plus mock-ups on real product photos, before any canvas board.
- Reviewing someone else's design: change only what the user named, keep the copy and the call to action, list your improvements separately, and compare the visible text with the original before sending.

## Checking a build

- The lead's own look comes first, in the turn the build reports, before showing or deploying (`SKILL.md` rule 5): open the after-picture of every spot the user named and write one line per spot, fixed or not, from the picture. Opening is not judging: repeating a helper's "every page reads and works" lets faults through that are plain in the picture.
- A mobile pass designs each section for the phone (recompose, cut, reorder); it does not shrink the desktop layout. "Fits, no overflow" is not a pass: a section that makes sense on desktop because everything is in view at once can lose its context on a phone.
- Proportionate to the change. A brand-new design: a background check by `runner` while the orchestrator carries on; how it checks is in the runner's agent file. A no-board change: a quick check against the pattern it copies or the user's description, at the widths and states the change touches. A tiny fix (text, one value, one line): the builder's own screenshot, which the lead opens; no separate checker.
- The checker reports the differences in text and attaches at most the 1-2 pictures that matter; the rest stay as files. The orchestrator opens those plus the after-picture of every spot the user named, and the merge ask carries the 1-2. Extras built but not in the design are removed or shown for a pick.
- One bug the user points out means the same check on every board and screen, inside the same round.
- **A small fix (a fault or a tweak in something that exists) gets one check round of at most 15 minutes**, counted from the start of the check. A round is: check, correct once what it finds, and your own look at the new after-picture. Put `Time box: 15` in the check's brief. When the time is up, or the fault is still there after that one correction, stop: tell the user what works, what doesn't, what was not checked and what you would do next. Don't start another round unless they ask for it. Only payments, sign-in and customer data (saving, changing, showing or deleting it) get more rounds; say so, with a clock time, when one starts. The look at the shipped version after a merge is one look, not a round.
- **A check of a fix starts from the user's words and screenshot, not from what was built.** First make the fault happen: the version they saw, the same kind of device, screen size and steps, with whatever their case had (the keyboard open, a slow connection, a signed-in account with real-looking data). Then the same steps on the fixed version, and a before and an after picture. A desktop browser made narrow is not a phone: for a keyboard, scroll or speed fault use a simulator or a real device, or say it was not checked there. If the fault can't be made to happen, the report says "could not reproduce", what was tried and what is missing (their device, their account, the exact step). That is never a pass, and you tell the user in those words.
- The check is against the `sources.md` case, not the brief: "does the exact case now work?" comes first in the checker's report. A builder's question answered "keep as is" is re-read against that case before the build is shown.

## Local previews and running apps

- **Say which one it is, every time:** the link's own text or the words right before it carry "practice" or "live". Practice: a preview, a local or test site, made-up data. Live: what customers use. Say it on the What's running page, in a merge or deploy ask and in the "done" message: "Practice link: …" and "Not live yet", or "Live now: …". If the user could mix up the two pages, name one thing they can see on only one of them. Links to a document, a PR or a session need no label.
- Give a local link the user can open. For phone testing give the LAN address, and check that it hasn't changed. Don't deploy for every change; push only when asked.
- One server per port. Never restart a server another session owns.
- Every brief stops what it started and shows that nothing is left running. Stray app copies add up and can hang the computer.
- No real-mouse or full-screen automation while the user may be at the computer. Use a headless browser instead. If a session starts one, stop it in that turn.
- Run only the tests a change needs; run the full suite once before a commit or PR. No typecheck for a CSS-only edit.

## Releases

- Know what deploys production, and make sure main equals what is live before merging.
- Before a release: merge the latest main, typecheck, test, clean build, preview, smoke-test. The user promotes.
- One worker commits, in logical chunks, only finished changes: no secrets, no `.orig` or build files, no very large images. One feature per commit.
- Several branches: trial-merge them in a scratch worktree and run the check on the result before main moves.

## Meetings

- Read the recorder's write-up, then the full transcript (write-ups miss items), then the user's own notes on who does what.
- Each problem raised goes into `sources.md` as the speaker's exact words with the time, plus the case that must work ("typed another address; the pin stayed on the first one"), before any summary or brief. A transcript helper is briefed to return quotes, never a short paraphrase: a paraphrase can flip the meaning, and then the build fixes the opposite.
- Clear direction from a meeting is recorded as agreed, not as leaning.
- Show the to-do list before anything goes onto a tracker.

## Trackers

- If the piece has a tracker, one worker owns it. After each batch: mark what is live as done, add new items with an owner, and report what is pending by owner. Writing to a shared tracker needs the user's yes.

## Incidents

- First a read-only investigation: timeline, root cause, who is affected, manual fixes, proposed fix. Build the fix only after the user's yes.

## Connectors and tools

- The switch is account-wide: `set_session_connector_enabled` changes every session and new chat, and the tools arrive the next turn. A task needs one that is off: turn it on yourself, say "turned on X (all sessions), usable next turn" and end the turn.
- Without `Track connectors: yes` in the profile: switch one off only on a yes. Every connector that is on adds cost to every session, so offer it once when many are on.
- With `Track connectors: yes` **off is the default**: a claude.ai connector is on only while a task needs it, and you switch them yourself.
  - The piece that needed it is finished: run `python3 -I $S/scripts/ledger-hook.py connectors X`. No other session used it in the last 2 h: switch it off and say so. Another one did: leave it on, or you cut that session off.
  - The hook line "CONNECTORS: switch off now" (at start, after a compaction, and on a prompt at most once per 2 h) is an order for that turn, not a hint: switch off every one it names, except one this turn's task needs, and say which.
  - Never off: Claude in Chrome, claude-artifacts, and any named in `Keep connectors on`.
- Known limit: the use log covers this computer only, the switch covers the whole account. A cloud session or another computer can lose a connector the log calls unused. A switch made in the app is only seen after the next `session_connectors_status`.
- Plugin and local servers can't be switched on inside a running chat; hiding or showing one works from the next new chat (*Start a new orchestrator*, step 6).

## Hand-over (only if the user asks for one)

1. Bring the ledger current; Now says what you were about to do. `detach_session` every live sub-session and write its id into Sessions.
2. `start_session` with `"user_asked"`, `"fresh"`, title `<Piece> orchestrator (n+1)`, prompt `/orchestrator resume <slug>`.
3. The new session runs `python3 -I $S/scripts/ledger-hook.py init <slug>` (registers it, prints the ledger and unsaved messages) and `detach_session self`. If the profile lists sidebar groups, it also runs `move_sessions` with `["self"]` into the ledger's Sidebar group (none noted: the one the profile names for this work). It keeps the ledger's What's running page and never makes a second one. It messages the live sessions so they report to it, then archives the old orchestrator.
4. Give the user the link in one line. A report that still reaches the old one is copied into the ledger.

## Project ledgers

A project can keep its own ledger at `docs/dev/ledger.md`. If one of its first lines is `<!-- orchestrator-sessions: <id> -->` with this session's id, the hooks print it at start, and never write in the project. If the project's own hook already prints it, only the header is printed. Keep it under 10,000 characters: longer hook output is cut to a preview. To move to per-piece ledgers, split the open work with `init`, then remove the project hook on the user's yes.

## Outside the desktop app

- **Terminal:** the ledger, hooks and helpers work; the session, sidebar, connector and keep-awake tools don't exist. Use subagents instead of sub-sessions and skip routing. Without the artifact tools there is no What's running page either.
- **A chat on the phone or the web:** no hooks, scripts or helpers. Keep the same rules by hand: the ledger as a file or artifact in that conversation, one line per ask, updated at the end of each turn, and never "done" before you checked the result.
- **A machine with no lasting home folder** (a cloud session): set `ORCH_HOME` to a folder that lasts.

## ETAs, stalls and wake-ups

- Agents work far faster than human-sized boxes suggest. Each brief has `Expected: N min` from the pace table in `templates/brief.md`. The Sessions line says `expect HH:MM` (start + Expected) and that is the ETA. The time box is a stop rule, never shown to the user.
- OVERDUE = expect + 10 min. **You are woken by yourself:** when your turn ends with a helper on `working · expect HH:MM`, a background hook (`asyncRewake`) watches the clock and the ledger, and wakes you with the OVERDUE line, once per helper and expect time. You arm nothing, but only the ledger counts: a Sessions line without `expect HH:MM` is never watched. When woken, look at the helper's last messages or files, then answer it, or stop it and carry on from what it wrote; give its line a new `expect` or its new status. The prompt hook also prints the line on any prompt.
- With the lid closed nothing runs: no helper, no timer, no hook. You are woken within about half a minute of the computer waking. Quitting the app ends the watch; resuming the session starts it again.
- Fallback timer, only on Claude Code older than 2.1.70 or on Windows: after starting a helper run Bash `run_in_background` with `python3 -I $S/scripts/ledger-hook.py late <slug> --after <Expected + 10>` (minutes, by the real clock). When it exits, the app wakes you with its output.
- Helpers never wait on a question: restart what they started once, or report blocked at once. Screenshot captures: check memory first, 90 s cap each, close what they open.
- Keep-awake: `mcp__ccd_host__request_keep_awake` with `until: "session_idle"` holds while the session has a turn or background task, so battery is used only while helpers run. A closed lid still sleeps.

## Stall watchdog (optional, macOS only, never installed by the plugin)

What it does: `scripts/watchdog.py`, plain Python, no model calls, no network. It reads every ledger and, once per item, shows a macOS notification when a helper is more than 10 min late or something has waited on the user for 2 h. It adds a `[watchdog]` line to that ledger's inbox, which the lead sees on its next turn. It tells the user; waking the lead is the plugin's own job (above). Only Sessions lines with `working · expect HH:MM` are watched.

Set it up only when the user asks for it (it is a background job on their computer):

1. Copy `scripts/watchdog.py` and `scripts/ledger-hook.py` to `~/.claude/orchestrators/.watchdog/bin/`. The plugin's own folder changes with every update, so the job must not point there. Repeat this copy after an update.
2. Write `~/Library/LaunchAgents/com.orchestrator.watchdog.plist`, with the user's full home path in place of `HOME`:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>com.orchestrator.watchdog</string>
  <key>ProgramArguments</key><array>
    <string>/usr/bin/python3</string><string>-I</string>
    <string>HOME/.claude/orchestrators/.watchdog/bin/watchdog.py</string>
  </array>
  <key>StartInterval</key><integer>600</integer>
</dict></plist>
```

3. On: `launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.orchestrator.watchdog.plist`. Off: `launchctl bootout gui/$(id -u)/com.orchestrator.watchdog`, then delete the plist. Log and state: `~/.claude/orchestrators/.watchdog/`.

## Handoffs and backlog

- **Handoffs.** When a helper or session finishes, add one short block under `## Handoffs` in `notes.md`: job name and date, then its exact names: branch, PR, changed files, functions, endpoints, data shapes, caveats. Copy them from the report's line 4; never retype from memory. About 5 lines each; drop a block once its work is merged and nothing depends on it. Every brief that depends on that job pastes the block word for word in its `From <job>:` field.
- **Backlog.** Every brief says "Do only this task"; helpers list anything else they notice under Out of scope (report line 5). File each item as one line under `## Backlog` in `notes.md` (date, item, where seen). Offer new ones as one question; start one only on a yes. Drop the declined ones.
- **Finish signal.** For each session started on this computer: `SendMessage` `{to, notify_when_idle: true}` with no message. The notice is one-shot. On it, read `list_events` (limit about 10) before calling the job done: an idle session may be waiting on a question. Subagents report through their task notification.
