# Stack: node-ts (Node.js + TypeScript bot/service)

## Toolchain
| Step | Command (inside the tier) |
|------|------|
| install | `npm ci` (or `pnpm i --frozen-lockfile` if `pnpm-lock.yaml` exists) |
| format | `npx prettier --write .` |
| lint | `npm run lint` |
| typecheck | `npx tsc --noEmit` |
| test | `npm test` (vitest/jest per `package.json`) |
| run (dev) | `npm run dev` |
| build | `npm run build` |

Use whatever scripts `package.json` defines; the above are defaults when it has none.

## Architecture conventions
- `src/` layered: `handlers/` (platform adapters: Telegram/Zalo/…) → `services/` (business logic, platform-agnostic)
  → `repositories/` (DB/cache) ; `config/` loads and validates env once at startup (zod or equivalent).
- Handlers stay thin: parse update → call a service → format the reply. No business logic in handlers.
- Conversation state is explicit (state machine / scene), persisted outside process memory if the bot scales horizontally.
- `strict: true` TypeScript; no `any` without a comment; errors are typed and mapped to user-safe replies.
- Async everywhere is awaited; long work goes to a queue/job, the webhook answers fast (< platform timeout).

## Testing
- Unit tests for services; handler tests with a fake platform client; no real network or tokens.
- Name tests after ACs/TCs: `it("AC-2: replies with menu when user sends /start", …)`.

## Implement checklist
- [ ] Input validated at the handler boundary
- [ ] Env vars added to `config/` schema and `.env.example`
- [ ] Idempotent handling of duplicate webhook deliveries (update_id / message id)
- [ ] Tests cover every AC of the task; `lint`, `tsc`, `test` all green

## Review checklist
- [ ] Matches TASK scope exactly; no unrelated refactors
- [ ] No secrets/tokens in code, logs, tests
- [ ] Unhandled promise rejections impossible; errors logged with context, user gets a safe message
- [ ] No blocking work inside the webhook request path
- [ ] Types sound (no unchecked casts of platform payloads)
