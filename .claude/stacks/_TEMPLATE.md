# Stack: <name>

> Copy this file to `.claude/stacks/<name>.md`, fill it in, then register a tier with
> `node scripts/tier.mjs add <tier> --stack <name>`. Implementer, reviewer, validator and hotfix all read it.

## Toolchain
| Step | Command (run inside the tier: `cd <tier>` or tool-specific `-C`/`--prefix`) |
|------|------|
| install | |
| format | |
| lint | |
| typecheck | |
| test | |
| run (dev) | |
| build | |

## Architecture conventions
- folder layout, layering, naming, error handling, config/env loading

## Testing
- framework, where tests live, how to mock the chat platform / external APIs, fixture rules

## Implement checklist
- [ ] …

## Review checklist
- [ ] …
