# Showrunner

One Claude Code session runs a long piece of work: it plans, briefs helpers, checks what they return and tells you what needs you. It keeps a short ledger on disk, so nothing is lost when the conversation is compacted.

Install: `/plugin install showrunner --marketplace mujahidomer/showrunner`

Start with `/orchestrator <name of your work>`. It needs `python3`.

This plugin runs code: `hooks/hooks.json` lists six hooks that read and write `~/.claude/orchestrators/`. They stay silent in every other session and send nothing over the network. Preferences go in one optional file, `~/.claude/orchestrators/profile.md`; there is an example in `skills/orchestrator/templates/profile.md`.

The README at the top of this repository has the full list of what the hooks read and write, the limits and how to uninstall.
