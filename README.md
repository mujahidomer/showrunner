# Showrunner for Claude Code

You talk to one Claude Code chat. It plans the work, hands the jobs to helpers, checks what they return and tells you what needs you. It keeps a short file on your computer, the *ledger*, so nothing is lost when the chat is compacted.

<p align="center">
<picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/chat-dark.png"><img src="docs/images/chat-light.png" width="408" alt="A chat. You type /orchestrator Birthday party and list three jobs. Claude asks you to pick one of two party names while both helpers work, then reports that the party plan is ready, the shopping list page is on step 4 of 4 and the party name still needs your pick."></picture>
<picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/whats-running-dark.png"><img src="docs/images/whats-running-light.png" width="408" alt="The What&#39;s running page at the same moment. Now: Shopping list page, by the Shopping helper, expected at 12:24. Waiting, with a yellow dot: Party name, needs you to pick 1 of 2 names. Next: Invitation. Done today: Party plan."></picture>
</p>

*The chat, shortened from a small test run that planned a birthday party, and the What's running page that opens beside it. The page is the real one, filled with example data.*

**Who it is for:** people who run work over days or weeks in Claude Code, with several sessions or subagents, and are tired of repeating themselves. For a quick one-off task you don't need it.

## Install

In a terminal:

```
claude plugin marketplace add mujahidomer/showrunner
claude plugin install showrunner@mujahidomer
```

On claude.ai: Plugins > Add > Add marketplace > `mujahidomer/showrunner`.

It needs `python3` (3.9 or newer, nothing else to install). On a Mac, `xcode-select --install` provides it. Without it the skill still loads, but the hooks stay silent and the ledger commands fail.

Start a new session after installing.

## First use

1. Open a session in your project and type `/orchestrator Checkout redesign` (any name for your piece of work).
2. Say what you want, in your own words. It creates the ledger and starts.
3. Answer when it asks. Everything that doesn't depend on your answer carries on.
4. Come back any time. The ledger returns by itself after a compaction, `/clear` or a restart. Or open a new chat and just say what you want: Claude looks for the session that owns it. To move the work to a new session for good: `/orchestrator resume <name>`.

If another plugin also has an `/orchestrator` command, use the full name: `/showrunner:orchestrator`.

## How it works

<p align="center">
<picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/how-it-works-dark.png"><img src="docs/images/how-it-works-light.png" width="600" alt="Diagram. You say what you want to one long chat and hear results and what needs you. The chat plans, hands out jobs and checks the work. Helpers build, design and check, and report back. The chat saves to the ledger, a short file on your computer, and reads it back after a compaction."></picture>
</p>

- **One chat for each piece of work.** This chat is the *orchestrator*. Small jobs it does itself. Big ones go to helpers.
- **Helpers do the big jobs.** They are subagents or separate sessions, and they work at the same time: independent changes each get their own builder. If a second one can't start, Claude says so and why. Their long output stays out of your chat.
- **The ledger remembers.** It holds what you asked, what is running, what needs you and what you decided. When Claude Code shortens a long chat (a *compaction*), the ledger is printed again and the work carries on.
- **It asks before the big steps.** It doesn't commit, push, merge, deploy, delete or message people without your yes.

## A new chat finds the old one

You don't need to remember which chat did what. Open a new chat, in any folder, and type your request. Once you have an orchestrator, Claude first looks for the earlier session that owns that work, archived ones too.

- **One clear match:** it reopens that session, sends it your words, checks that it started and gives you the link. Then it asks whether to archive the new chat, or does it without asking if your profile says `Archive new chats after hand-over: yes`.
- **Two could be it:** it asks you which one.
- **No match, or a quick question:** it answers right there and doesn't mention the search.

You don't need `/orchestrator` for this. If you want a separate chat, say "new chat" in your message.

- **If the old session doesn't start:** the app can hold a message between two sessions, for example when only one of them bypasses permissions. Claude then saves your request in the old orchestrator's inbox, keeps the new chat and tells you the one thing to do.
- **Permission prompts:** depending on your permission mode, the app can ask you before Claude searches, reopens or messages a session.
- **It costs a few extra steps** at the start of a new chat about work, and it depends on Claude judging the match.
- **Turn it off** with one line in `~/.claude/orchestrators/profile.md`: `Find earlier sessions: off`.
- Only in the Claude desktop app. In a terminal or an automated run it stays silent.

## The What's running page

Each new orchestrator makes one web page, opens it beside the chat in the Claude desktop app and gives you its link once. It opens again whenever you invoke the skill. Open it on any device where you are signed in to claude.ai.

- **Now:** what is running, with the latest step and the expected time. Click a job to see all its steps.
- **Waiting:** what is on hold, and for what. A yellow dot means it needs you.
- **Next** and **Done today:** what comes after, and what is finished.

It refreshes by itself every 15 seconds and shows times in your own time zone.

- **Private to you.** Claude publishes the page in your own claude.ai account and only you can open it, unless you share it. Your job titles, short status lines and steps are stored there.
- **It needs Claude's artifact tools** (`claude-artifacts`). If a session doesn't have them, for example in a terminal or on some plans, Claude says so once and works without the page.
- **Turn it off** with one line in `~/.claude/orchestrators/profile.md`: `What's running page: off`.

## Your own rules

<p align="center">
<picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/your-rules-dark.png"><img src="docs/images/your-rules-light.png" width="600" alt="Diagram. The Showrunner plugin is the same for everyone and updates replace it. Sam&#39;s computer and Alex&#39;s computer each have their own profile.md with their own name, tone and helper model."></picture>
</p>

Everyone keeps their own rules, in one file on their own computer: `~/.claude/orchestrators/profile.md`. It is optional. Updates never touch it, and without it you get neutral defaults.

Write in it anything Claude should always know: your name, tone (for example "ADHD mode"), sidebar groups, which model helpers use.

```
- Call me: Sam
- Tone: ADHD mode
- Helper model: opus
```

Start from [the example](plugin/skills/orchestrator/templates/profile.md). Your rules win over the plugin's defaults. Don't edit the plugin itself: the next update would overwrite it.

## Updates

**Desktop app:** no restart. Keep *Sync automatically* on for this marketplace. The app looks for updates about every 20 minutes and loads them into the chats you have open. An open orchestrator then reads the new rules by itself on your next message.

**Terminal:** automatic updates are off by default for marketplaces like this one. Turn them on once: `/plugin` > Marketplaces > select this marketplace > turn on auto-update. By hand: `/plugin`, then update it there. In a session that is already open, run `/reload-plugins`.

See [CHANGELOG.md](CHANGELOG.md) for what changed.

## What runs on your computer

**This plugin runs code.** Claude Code shows only a general trust warning when you install, so read this part. The hooks are listed in [plugin/hooks/hooks.json](plugin/hooks/hooks.json). They run [one Python script](plugin/skills/orchestrator/scripts/ledger-hook.py), with your user account.

In a session that is not an orchestrator they save nothing and print nothing, with one exception: the first message of a new chat in the desktop app gets one line that tells Claude to look for the earlier session, and Claude may read the steps for that (`first-message.md`) without a permission prompt. They do start for every session: a small shell check first, and once you have an orchestrator folder, the script reads your ledgers' session lists to see whether this session is in one. In an orchestrator session:

| When | What the hook does |
|---|---|
| Session starts, `/clear`, compaction | Prints the ledger, your profile and recent sources for Claude |
| You send a message | Saves your message to `inbox.md` in plain text; reminds Claude of open asks, late helpers and 3 or more asks behind one builder; moves finished items to `archive.md` |
| You send the first message of a new chat (not an orchestrator, desktop app only) | Prints one line for Claude: find the earlier session that owns this work |
| Before compaction | Tells the summary what to keep |
| A helper starts | Gives it the helper rules |
| While a helper works | Watches the clock in the background and wakes Claude once when a helper is 10 minutes late (Claude Code 2.1.70 or later, macOS and Linux) |
| Claude reads a picture over 1600 px (macOS) | Makes a smaller copy and reads that one, without a permission prompt for that read |
| Claude reads the plugin's own `first-message.md` (any session) | Allows that one read without a permission prompt |
| Claude sends you a picture | Refuses if Claude never opened it |
| Claude uses a tool | Counts its own hands-on steps and, at 5, 10 and 20 in a turn, names what to hand to a helper; reminds it to keep the What's running page true (a new job without its row, a job changed without its plan line, a wrong step time, old lines beside a new one, 3 or more lines under Now for one job) |
| Claude finishes a reply | If a job on the What's running page changed and its plan line didn't, or an old plan line looks like the same work as a new one, asks Claude once to fix that before it stops. Otherwise nothing |

- **Reads:** the messages and tool names Claude Code passes to hooks; the ledger folder; `docs/dev/ledger.md`, `docs/dev/sources.md` and `.claude/settings*.json` in your project; a session's transcript: its start after `/clear` or a resume, to find the ledger again, and its latest part when Claude sends you a picture, to see whether Claude opened that picture. In a chat that is not an orchestrator, when you send a message: whether its transcript already has one. On its first message also the desktop app's own record of that chat (macOS), only to see whether another session or a schedule started it. The command that sets up an orchestrator looks at that same record, and at whether the folder has git.
- **Writes:** `~/.claude/orchestrators/` (or `$ORCH_HOME`), and small temporary files in your system's temp folder. Nothing in your projects.
- **Sends:** the hooks send nothing. No network, no telemetry. The What's running page is written by Claude with its own artifact tools, not by the hooks. What the hooks print becomes part of your Claude conversation, like anything else you type there.
- **Private data:** `inbox.md` holds your messages word for word. Don't paste secrets, and don't share that folder.

Off unless you switch it on in your profile: a log of which connectors your sessions use (`Track connectors: yes`; the orchestrator then also switches off, for your whole account, the ones no session on this computer used in 2 hours, except those in `Keep connectors on:`), helper rules in all app sessions, and a hint in projects that have a ledger.

**Stall watchdog (optional, macOS only).** A background job that notifies you when a helper is late. The plugin never installs it. [The playbook](plugin/skills/orchestrator/playbook.md) has the steps, or ask your orchestrator to set it up.

## Uninstall

```
claude plugin uninstall showrunner@mujahidomer
```

Your ledgers stay. Delete `~/.claude/orchestrators/` yourself if you don't want them. If you set up the watchdog, turn it off first: `launchctl bootout gui/$(id -u)/com.orchestrator.watchdog`, then delete `~/Library/LaunchAgents/com.orchestrator.watchdog.plist`.

## Known limits

- Built for the Claude desktop app's Code tab on macOS. In a terminal, the ledger, hooks and helpers work, but starting and filing sub-sessions does not, and there is no What's running page without the artifact tools.
- Linux: written to work, not tested. Pictures are not made smaller there. Windows: not tested; the hooks need `sh` and `python3`.
- In cloud sessions the ledger lasts only as long as the machine; set `ORCH_HOME` to a folder that is kept.
- Don't install two plugins with the same name: only one copy's hooks run.
- It uses more tokens than a single session, because helpers do their own reading and checking.

## Development

`python3 tests/test_hooks.py` runs the tests in a throwaway folder. Each release needs a new `version` in `plugin/.claude-plugin/plugin.json`, the only place it is set.

MIT licence, see [LICENSE](LICENSE).
