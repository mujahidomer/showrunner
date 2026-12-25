# Showrunner

You talk to one Claude Code chat. It plans the work, hands the jobs to helpers, checks what they return and tells you what needs you. It keeps a short file on your computer, the ledger, so nothing is lost when the chat is compacted.

Install: `/plugin install showrunner --marketplace mujahidomer/showrunner`

Start with `/orchestrator <name of your work>`. It needs `python3`.

This plugin runs code: `hooks/hooks.json` lists seven hooks that read and write `~/.claude/orchestrators/`. In other sessions they stay silent, except for one line on the first message of a new chat in the desktop app: it tells Claude to look for the earlier session that owns the work. They send nothing over the network. New orchestrators also get a private What's running page in your claude.ai account, when Claude has the artifact tools; one line in your preferences turns it off.

Your own rules go in one optional file on your computer, `~/.claude/orchestrators/profile.md`. Updates never touch it. There is an example in `skills/orchestrator/templates/profile.md`.

The README at the top of this repository has pictures of it in use, the full list of what the hooks read and write, the limits and how to uninstall.
