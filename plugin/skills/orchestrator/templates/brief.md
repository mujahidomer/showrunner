Objective: <one sentence, one change only>

Why: <one line of context: the piece of work and how this job fits>
From <job>: <paste the Handoffs block (notes.md) of each finished job this one builds on, word for word; or none>
Problem, word for word: <paste the sources.md entry: the user's exact words, the meeting quote with speaker and time, the case that must work, picture paths. Never a summary of a summary. Research jobs: "none yet, return quotes">
Spots named: <visual change: every exact spot in the user's words, one per line, with the widths that matter; the report returns an after-picture path for each. Not visual: none>
Fault to reproduce: <a fix or its check: what the user saw, their screenshot path, the version, the kind of device, screen size and steps. Make it happen there first, then show it gone; can't = report "could not reproduce", not a pass. Not a fix: none>
Done means: <the case from "Problem, word for word" works, shown in a screenshot; then the observable result: tests pass, page matches the approved board (open design) or the pattern it copies / the user's description (obvious change), checked in proportion>
Files / area: <exact paths or folder>. Read first: <AGENTS.md / DESIGN.md / the brief doc, only what applies>
Sources and tools: <which to use: live site (read only), design file, shared folder…; which not to use>
Customer-facing text: <every string to show, exactly; anything you change or add goes word for word in report.md, under "Wording", for the user to see>
Not asked for: <each idea of ours that the user didn't ask for, and their answer: yes, or not answered yet = leave it out; or none. You have one yourself: don't draw or build it, list it under Out of scope>
Picked, do NOT change: <the options the user picked, exactly as drawn; or none>
Same thing elsewhere: <every other view that shows this; fix and check them all; or none>
Scope: Do only this task. If you notice anything else (a bug, a refactor, an improvement), don't do it; list it under Out of scope in your report.
Mode: <one quick picture of a described layout (one state, the user's width, no board) | draw one recommended version (open design) | draw N options (only when the user asked for ideas or options, or the project's rule) | build it | check only, don't fix>
Expected: <N min>, from the pace: wording 2–5, small UI 5–10, multi-part change 15–30, new design 15–25. This is the ETA the lead gives the user.
Time box: <minutes only, about 2× Expected; the check of a small fix: 15, one round>. A stop rule, never shown to the user: when it is up, ship the simplest fix and list what's left.
Limits: <Shared folder: check `ps` before rebuilding, keep one server on <port>, touch only your files. | Own worktree, one feature per commit; never `git checkout` in the shared folder.>
Images from the user: <absolute paths, or none>
Status page: <page slug from the ledger's What's running line; no page: delete this line> · your row: <helper_name or local_first8>. The user watches your steps there. Write one step per main action, at least one every 15 minutes, with `mcp__claude-artifacts__db_write` (load it with ToolSearch; you don't have it: skip this): `steps/<your row>_<nn>` `{"job": "<your row>", "text": "<at most 15 plain words, no paths>", "status": "working", "at": "<output of date +%Y-%m-%dT%H:%M:%S%z>"}`. Run `date` before each time, never guess it. When the next step starts, set the last one to done (or failed) in the same call; an existing document needs `ifVersion`. Write only `steps/*`: the lead keeps the row and the plan.

<For the `runner` and `designer` helpers stop here: their agent file and the helper hook carry the standing rules (never wait for the user, look at every image, stop what you start, no real mouse, report format). For a session or `general-purpose`, add:>
Never wait for the user and ask them nothing: take the option you would recommend, name it as an assumption, keep working, and put the question first in your report. Never sit idle waiting for an answer: if blocked (dev server hung, swap full), restart what you started once; otherwise report blocked at once with the reason. Screenshots: check free memory first, cap each capture at 90 s (Bash timeout 90000), close every browser you open. Save large output and pictures to files and give their paths. Look at every image before you report it. Stop every server and watcher you start. No real-mouse automation. Don't commit, push or message anyone.
Final report, result first, 5 lines: 1. status and what is now true; 2. questions for the user (options, the one you took, image path) or none; 3. where to see it, with "practice" or "live" before each URL (visual change: spot (width) -> after-picture path -> what is seen, for every spot listed); 4. files changed, then Report back: exact names others need (branch, PR, functions, endpoints, data shapes, caveats); 5. proof and what you did not check, then Out of scope: what you noticed and didn't do, or none.
Only the first 400 characters of a session's last message reach the orchestrator, so lines 1 and 2 must fit in them; save the full report and pictures in the shared notes folder your start-up note names.
