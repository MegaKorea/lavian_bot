# LAVIAN-BOT agent-team — POSIX control plane (macOS / Linux / WSL).
# On Windows use scripts/team.ps1 instead. Each recipe line runs in its own shell: no `cd` across lines.
.PHONY: claude claude-resume status lint sync checkout-all tiers

SESSION ?= lavian-work

# Start or attach a persistent tmux session running Claude (auto /start-session).
claude:
	@if command -v tmux >/dev/null 2>&1; then \
		if tmux has-session -t $(SESSION) 2>/dev/null; then tmux attach-session -t $(SESSION); \
		else tmux new-session -d -s $(SESSION) "claude '/start-session'" && tmux attach-session -t $(SESSION); fi; \
	else claude '/start-session'; fi

claude-resume:
	claude --continue

status:
	node scripts/spec.mjs status
	node scripts/tier.mjs status

lint:
	node scripts/spec.mjs lint

sync:
	node scripts/tier.mjs sync

checkout-all:
	node scripts/tier.mjs checkout $(or $(branch),main)

tiers:
	node scripts/tier.mjs list
