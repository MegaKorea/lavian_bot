# Git & tiers (golden rules)

- The super-repo holds **no application code**. Only: `.claude/`, `spec/`, `docs/`, `scripts/`, `.github/`,
  top-level markdown, `.gitmodules`, `Makefile`, dotfiles. App code goes inside a registered tier
  (`.claude/tiers.json`). A PreToolUse hook blocks writes elsewhere.
- Committing in a submodule tier is two commits:
  1. inside the tier: `git -C <tier> add … && git -C <tier> commit -m "…"`
  2. in the super-repo: `git add <tier> && git commit -m "chore: bump <tier> ref (TASK-XXX-YY)"`
- Prefer `git -C <dir>` over `cd <dir> && …`.
- Commit messages: Conventional Commits, scoped by task id when one exists:
  `feat(TASK-003-02): add webhook signature check`, `fix(hotfix): handle empty message`.
- Commit or push **only when the user asks**. Never force-push, never `reset --hard`, never discard
  uncommitted work in a submodule — stash it (`git -C <tier> stash push -m "…"`).
- Pull safely: `node scripts/tier.mjs sync` (ff-only, no recursive auto-merge).
