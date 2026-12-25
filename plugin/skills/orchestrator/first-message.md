# First message of a new chat: find the session that owns this work

For a chat that is not an orchestrator. Skip all of it, silently, for a quick question, when the user wants a new or separate chat, when another session or a schedule started this chat, or when the session tools below don't exist. `$S` is this file's folder.

1. **Search by subject, not by folder.** Try two or three wordings (the thing, its page, its project).
   - `python3 -I "$S/scripts/ledger-hook.py" find <words>`: orchestrators, finished ones too, by title, goal and asks. It matches any one word, so a hit proves nothing yet. Command not allowed: go on without it.
   - `search_session_transcripts` with `include_archived: true` (load it with `ToolSearch`), also when `find` had a hit.
2. **Decide.** A match built or owns this exact thing. Confirm it by its title plus its ledger or last messages (`list_events`); a shared word or project is not enough.
   - None: do the work here. Don't mention the search.
   - Two could be it: ask the user which one, and do nothing else yet.
   - One: `unarchive_session` if it is archived. `SendMessage` to its session id: the user's exact words first, then links, picture paths and what you found. Don't do the work here as well.
3. **Make sure it arrived.** "Sent", "queued" or "unconfirmed" is not enough: a message between two sessions can be held and expire. Look with `list_events`, again after about a minute: does it show your message and work on it?
   - Yes: say in one line where it went, with its link: `[title](#<session id>)`.
   - No: don't send it again. It has a ledger: save the request there: `python3 -I "$S/scripts/ledger-hook.py" pass-on <slug> <<'REQUEST'`, the same text, then `REQUEST` on its own line. Keep this chat. Tell the user it has not started, and the one thing to do: open [title](#<session id>) and write "go on" there (no ledger: paste the request there). Never change a session's permission mode.
4. **This chat, only once the old session is really working:** ask whether to archive it. Only if the NEW CHAT line says the profile allows it without asking: say so, then run `archive_session` with `self`.
