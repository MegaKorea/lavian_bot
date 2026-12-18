---
name: devops
description: Cross-cutting DevOps for LAVIAN-BOT — CI workflows inside each tier (.github/workflows), Dockerfiles, compose, deploy scripts, webhook/bot hosting setup, env templates. TRIGGER for CI/CD, Docker, deployment, infra or environment configuration requests.
argument-hint: "<devops task>"
---

Task: **$ARGUMENTS**

## Rules
- CI lives **inside each tier** (`<tier>/.github/workflows/*.yml`), never in the super-repo (it has no buildable code).
- Typical per-tier pipeline: install → lint → typecheck → test → build → (main only) deploy.
- Secrets come from the CI secret store / host env — never from files in git. Update `.env.example` when you add a variable.
- Bots: document how the webhook URL is set per environment (dev tunnel vs. prod) and how to rotate the token.
- Anything that deploys, changes DNS/webhooks of a live bot, or touches production data: describe the exact
  command and ask the user before running it.
- If the change is M+ (new environment, new service, new infra component), route through `/spec-write` first.

## Steps
1. Read `.claude/tiers.json` and the stack profile of the tier(s) involved; read existing CI/Docker files first.
2. Make the change; validate locally where possible (`docker compose config`, `act -n`, YAML lint).
3. Report files changed and the manual steps the user must do (secrets to add, webhooks to set).
