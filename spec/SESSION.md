# Session handoff

## Completed
- Agent-team scaffold installed (CLAUDE.md, .claude/ agents/skills/commands/rules/stacks/hooks, spec engine, scripts).

## In Progress
- Nothing.

## Uncommitted work
- Whole scaffold (super-repo initialised, no commit yet).

## Open Questions
- Project Overview in `CLAUDE.md` is TODO: LAVIAN-BOT là bot gì, kênh nào, cho ai?
- Which tiers/stacks? (e.g. `lavian-bot-core` node-ts or python, `lavian-admin` react) and their git URLs.

## Known Issues
- None.

## Resume Prompt
Fresh project. Ask the user for the Project Overview and the first tier(s), register them with
`node scripts/tier.mjs add <name> --stack <stack> [--repo <url>]`, then run the first feature through `/feature "<desc>"`.
