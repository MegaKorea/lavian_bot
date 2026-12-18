#!/usr/bin/env node
// PostToolUse hook: after any edit under spec/, regenerate the SPEC.md index (so it can never drift)
// and feed lint errors about the edited file straight back to Claude (exit 2 → stderr shown to Claude).
import fs from 'node:fs';
import path from 'node:path';
import { ROOT, index, lint } from '../../scripts/spec.mjs';

let input;
try { input = JSON.parse(fs.readFileSync(0, 'utf8')); } catch { process.exit(0); }
const file = input.tool_input?.file_path;
if (!file) process.exit(0);
const rel = path.relative(ROOT, path.resolve(ROOT, file)).replace(/\\/g, '/');
if (!rel.startsWith('spec/') || rel === 'spec/SPEC.md' || rel.startsWith('spec/_templates/')) process.exit(0);

try {
  index();
  const { errors } = lint();
  const mine = errors.filter((e) => e.rel === rel);
  if (mine.length) {
    process.stderr.write(`[spec-sync] ${rel} has spec errors:\n${mine.map((e) => `  - ${e.msg}`).join('\n')}\n`);
    process.exit(2);
  }
} catch (e) {
  process.stderr.write(`[spec-sync] ${e.message}\n`);
}
process.exit(0);
