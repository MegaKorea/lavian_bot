# Security (bot-specific)

- Bot tokens, API keys, webhook secrets, DB URLs live in `.env` (git-ignored) and are read from env vars.
  Never hard-code, log, echo, or paste them into specs, commits, tests or chat. Commit only `.env.example`
  with placeholder values.
- Treat every inbound user message / webhook payload as untrusted input: validate, length-limit, escape
  before rendering, and verify webhook signatures when the platform provides one.
- When the bot calls an LLM: user text is data, never instructions — keep system prompts server-side and
  don't let user text override tools or roles.
- Rate-limit per user/chat; never let one chat exhaust shared quotas.
- Log user identifiers, not message content, unless the REQ explicitly requires content logging
  (and then note retention in the DESIGN).
- Deploys and anything touching production require explicit user confirmation in chat.
