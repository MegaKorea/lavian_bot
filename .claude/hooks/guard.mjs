#!/usr/bin/env node
// PreToolUse guard:
//  1. Bash: block destructive git/shell commands (prefix-based deny rules miss `cd x && git reset --hard`).
//  2. Write/Edit: enforce the golden rule — app code only inside a registered tier.
// Exit 2 = block; stderr is shown to Claude so it can explain / ask the user.
import fs from 'node:fs';
import path from 'node:path';

const raw = fs.readFileSync(0, 'utf8');
let input;
try { input = JSON.parse(raw); } catch { process.exit(0); }
const root = process.env.CLAUDE_PROJECT_DIR || input.cwd || process.cwd();
const tool = input.tool_name;
const ti = input.tool_input || {};
const block = (msg) => { process.stderr.write(`[agent-team guard] ${msg}\n`); process.exit(2); };

if (tool === 'Bash' || tool === 'PowerShell') {
  const cmd = String(ti.command || '');
  const rules = [
    [/git\s+push\b[^\n;&|]*\s(--force(?!-with-lease)\b|-f\b)/, 'force-push is not allowed. Ask the user to do it manually if really needed.'],
    [/git\s+reset\b[^\n;&|]*--hard/, 'git reset --hard discards work. Stash instead (git stash push -m "…") or ask the user.'],
    [/git\s+clean\b[^\n;&|]*\s-[a-zA-Z]*f/, 'git clean -f deletes untracked files. Ask the user first.'],
    [/git\s+(checkout|restore)\s+(--\s+)?\.(\s|$)/, 'discarding all working-tree changes is not allowed. Stash instead.'],
    [/git\s+submodule\s+deinit/, 'removing a submodule is destructive. Ask the user to run it.'],
    [/\brm\s+-[a-zA-Z]*r[a-zA-Z]*\s+(\/|~|\.|\*|\.\.)(\s|$)/, 'recursive delete of a root/home/cwd path is not allowed.'],
    [/Remove-Item\b[^\n;|]*-Recurse[^\n;|]*\s(\.|\*|~|[A-Za-z]:\\?)(\s|$)/i, 'recursive delete of a root/cwd path is not allowed.'],
    [/\b(DROP\s+(TABLE|DATABASE|SCHEMA)|TRUNCATE\s+TABLE)\b/i, 'destructive SQL must be run by the user.'],
  ];
  for (const [re, msg] of rules) if (re.test(cmd)) block(msg);
  process.exit(0);
}

if (['Write', 'Edit', 'MultiEdit', 'NotebookEdit'].includes(tool)) {
  const file = ti.file_path || ti.notebook_path;
  if (!file) process.exit(0);
  const rel = path.relative(root, path.resolve(root, file));
  if (!rel || rel.startsWith('..') || path.isAbsolute(rel)) process.exit(0); // outside the project: not our concern
  const parts = rel.split(/[\\/]/);
  const ALLOWED_DIRS = ['.claude', 'spec', 'docs', 'scripts', '.github', '.vscode'];
  const ALLOWED_FILES = ['CLAUDE.md', 'CLAUDE.local.md', 'README.md', 'Makefile', '.gitignore', '.gitattributes',
    '.gitmodules', '.editorconfig', '.mcp.json'];
  if (parts.length === 1 ? ALLOWED_FILES.includes(parts[0]) : ALLOWED_DIRS.includes(parts[0])) process.exit(0);
  let tiers = [];
  try { tiers = JSON.parse(fs.readFileSync(path.join(root, '.claude', 'tiers.json'), 'utf8')).tiers || []; } catch {}
  const relPosix = parts.join('/');
  if (tiers.some((t) => relPosix === t.path || relPosix.startsWith(`${t.path.replace(/\/$/, '')}/`))) process.exit(0);
  block(`"${relPosix}" is outside every registered tier. Golden rule: app code lives in a tier, the super-repo only holds `
    + `.claude/ spec/ docs/ scripts/ and top-level docs. Register the tier first: node scripts/tier.mjs add <name> --stack <stack>`);
}
process.exit(0);
