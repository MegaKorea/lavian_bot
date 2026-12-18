#!/usr/bin/env node
// SessionStart hook: inject live spec state + last handoff so every session (and every
// post-compaction context) starts oriented without reading files manually.
import fs from 'node:fs';
import path from 'node:path';
import { ROOT, statusReport, index } from '../../scripts/spec.mjs';

try {
  index();
  const parts = ['# LAVIAN-BOT agent-team — live state', '```', statusReport(), '```'];
  const session = path.join(ROOT, 'spec', 'SESSION.md');
  if (fs.existsSync(session)) {
    const m = fs.readFileSync(session, 'utf8').match(/## Resume Prompt\s*\n([\s\S]*?)(?:\n## |\s*$)/);
    if (m && m[1].trim()) parts.push('## Last handoff (spec/SESSION.md → Resume Prompt)', m[1].trim());
  }
  const claude = fs.readFileSync(path.join(ROOT, 'CLAUDE.md'), 'utf8');
  if (claude.includes('TODO(owner)')) parts.push('⚠️ CLAUDE.md → Project Overview is still TODO — ask the user before writing the first REQ.');
  parts.push('Reminder: classify every request with the Request Routing Protocol and start replies with a `Route:` line.');
  console.log(parts.join('\n'));
} catch (e) {
  console.log(`(agent-team session-start hook: ${e.message})`);
}
