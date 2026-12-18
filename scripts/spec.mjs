#!/usr/bin/env node
// spec.mjs — spec engine for the LAVIAN-BOT agent-team.
// Allocates IDs, enforces the status state machine, checks gates, lints references,
// and regenerates the AUTO-INDEX tables in spec/SPEC.md. Zero dependencies (Node ≥ 18).
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

export const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const SPEC = path.join(ROOT, 'spec');
const TIERS_FILE = path.join(ROOT, '.claude', 'tiers.json');

export const TYPES = {
  REQ:    { dir: 'requirements', re: /^REQ-(\d{3})$/,          required: ['id', 'title', 'status', 'created'] },
  DESIGN: { dir: 'design',       re: /^DESIGN-(\d{3})$/,       required: ['id', 'req', 'status', 'created'] },
  TASK:   { dir: 'tasks',        re: /^TASK-(\d{3})-(\d{2})$/, required: ['id', 'title', 'req', 'design', 'target', 'size', 'status'] },
  TEST:   { dir: 'test-plans',   re: /^TEST-(\d{3})-(\d{2})$/, required: ['id', 'task', 'status'] },
  ADR:    { dir: 'adr',          re: /^ADR-(\d{3})$/,          required: ['id', 'title', 'status', 'date'] },
};

// Allowed status transitions (the state machine). `superseded` is terminal.
export const TRANSITIONS = {
  REQ:    { draft: ['confirmed', 'superseded'], confirmed: ['validated', 'draft', 'superseded'], validated: ['superseded'], superseded: [] },
  DESIGN: { draft: ['approved', 'superseded'], approved: ['draft', 'superseded'], superseded: [] },
  TASK:   { pending: ['in-progress', 'blocked'], 'in-progress': ['implemented', 'blocked'], implemented: ['reviewed', 'in-progress'],
            reviewed: ['done', 'in-progress'], done: [], blocked: ['pending', 'in-progress'] },
  TEST:   { draft: ['ready'], ready: ['draft'] },
  ADR:    { proposed: ['accepted', 'superseded'], accepted: ['deprecated', 'superseded'], deprecated: ['superseded'], superseded: [] },
};
const SIZES = ['XS', 'S', 'M', 'L'];
const TERMINAL_OK = { TASK: ['implemented', 'reviewed', 'done'] }; // "dependency satisfied" statuses

// ── frontmatter ──────────────────────────────────────────────────────────────
export function parseFM(text) {
  const m = text.match(/^---\r?\n([\s\S]*?)\r?\n---/);
  if (!m) return null;
  const fm = {};
  for (const line of m[1].split(/\r?\n/)) {
    const mm = line.match(/^([A-Za-z_][\w-]*):\s*(.*)$/);
    if (mm) fm[mm[1]] = mm[2].trim().replace(/^["']|["']$/g, '');
  }
  return fm;
}
function setFM(text, key, value) {
  const m = text.match(/^---\r?\n([\s\S]*?)\r?\n---/);
  if (!m) throw new Error('no frontmatter');
  const re = new RegExp(`^${key}:.*$`, 'm');
  const body = re.test(m[1]) ? m[1].replace(re, `${key}: ${value}`) : `${m[1]}\n${key}: ${value}`;
  return text.replace(m[1], () => body);
}
const list = (v) => (v || '').replace(/[\[\]]/g, '').split(',').map((s) => s.trim()).filter(Boolean);
const today = () => new Date().toISOString().slice(0, 10);
const typeOf = (id) => Object.keys(TYPES).find((t) => TYPES[t].re.test(id));

// ── loading ──────────────────────────────────────────────────────────────────
export function loadAll() {
  const items = new Map();
  for (const [type, t] of Object.entries(TYPES)) {
    const dir = path.join(SPEC, t.dir);
    if (!fs.existsSync(dir)) continue;
    for (const f of fs.readdirSync(dir).filter((f) => f.endsWith('.md')).sort()) {
      const file = path.join(dir, f);
      const text = fs.readFileSync(file, 'utf8');
      const name = f.slice(0, -3);
      items.set(name, { type, name, file, rel: path.relative(ROOT, file).replace(/\\/g, '/'), fm: parseFM(text) || {}, text });
    }
  }
  return items;
}
export function loadTiers() {
  try { return JSON.parse(fs.readFileSync(TIERS_FILE, 'utf8')).tiers || []; } catch { return []; }
}
const byType = (items, type) => [...items.values()].filter((i) => i.type === type);
const tasksOf = (items, num) => byType(items, 'TASK').filter((t) => t.name.startsWith(`TASK-${num}-`));
const numOf = (id) => id.match(/-(\d{3})/)?.[1];

// ── create ───────────────────────────────────────────────────────────────────
function fillTemplate(type, vars) {
  let text = fs.readFileSync(path.join(SPEC, '_templates', `${type}.md`), 'utf8');
  for (const [k, v] of Object.entries(vars)) text = text.replaceAll(`{{${k}}}`, v ?? '');
  return text.replace(/\{\{\w+\}\}/g, '');
}
function writeNew(type, id, vars) {
  const file = path.join(SPEC, TYPES[type].dir, `${id}.md`);
  if (fs.existsSync(file)) die(`${id} already exists: ${path.relative(ROOT, file)}`);
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, fillTemplate(type, { id, date: today(), ...vars }));
  index();
  console.log(path.relative(ROOT, file).replace(/\\/g, '/'));
}
const nextSeq = (items, type) => {
  const nums = byType(items, type).map((i) => Number(numOf(i.name)));
  return String((nums.length ? Math.max(...nums) : 0) + 1).padStart(3, '0');
};

function cmdNew(args, opts) {
  const items = loadAll();
  const kind = (args[0] || '').toUpperCase();
  switch (kind) {
    case 'REQ': {
      if (!args[1]) die('usage: new req "<title>" [--size L] [--affects tier1,tier2] [--supersedes REQ-001]');
      return writeNew('REQ', `REQ-${nextSeq(items, 'REQ')}`, { title: args[1], size: opts.size || 'L', affects: opts.affects || '', supersedes: opts.supersedes || '' });
    }
    case 'DESIGN': {
      const req = args[1];
      if (!req || !items.has(req) || typeOf(req) !== 'REQ') die('usage: new design REQ-XXX (REQ must exist)');
      return writeNew('DESIGN', `DESIGN-${numOf(req)}`, { req });
    }
    case 'TASK': {
      const design = args[1];
      if (!design || !items.has(design) || typeOf(design) !== 'DESIGN' || !args[2] || !opts.target)
        die('usage: new task DESIGN-XXX "<title>" --target <tier> [--size S] [--depends TASK-XXX-01,…]');
      const n = numOf(design);
      const seq = tasksOf(items, n).map((t) => Number(t.name.slice(-2)));
      const id = `TASK-${n}-${String((seq.length ? Math.max(...seq) : 0) + 1).padStart(2, '0')}`;
      if (!loadTiers().some((t) => t.name === opts.target)) warn(`target "${opts.target}" is not a registered tier (node scripts/tier.mjs list)`);
      return writeNew('TASK', id, { title: args[2], design, req: items.get(design).fm.req || `REQ-${n}`, target: opts.target, size: (opts.size || 'S').toUpperCase(), depends: opts.depends || '' });
    }
    case 'TEST': {
      const task = args[1];
      if (!task || !items.has(task) || typeOf(task) !== 'TASK') die('usage: new test TASK-XXX-YY (TASK must exist)');
      return writeNew('TEST', task.replace('TASK', 'TEST'), { task });
    }
    case 'ADR': {
      if (!args[1]) die('usage: new adr "<title>" [--relates DESIGN-001]');
      return writeNew('ADR', `ADR-${nextSeq(items, 'ADR')}`, { title: args[1], relates: opts.relates || '' });
    }
    default: die('usage: new <req|design|task|test|adr> …');
  }
}

// ── status changes ───────────────────────────────────────────────────────────
function cmdSet([id, status], opts) {
  const items = loadAll();
  const it = items.get(id);
  if (!it || !status) die('usage: set <ID> <status> [--force]');
  const from = it.fm.status;
  const allowed = TRANSITIONS[it.type][from] || [];
  if (!allowed.includes(status) && !opts.force) die(`${id}: ${from} → ${status} not allowed. Allowed: ${allowed.join(', ') || '(terminal)'}`);
  let text = setFM(it.text, 'status', status);
  if (it.type !== 'TASK' && it.type !== 'TEST' && /^## Changelog/m.test(text))
    text = text.replace(/(^## Changelog\s*\n(?:- .*\n?)*)/m, (s) => `${s.trimEnd()}\n- ${today()} — status ${from} → ${status}\n`);
  fs.writeFileSync(it.file, text);
  index();
  console.log(`${id}: ${from} → ${status}`);
}

// ── gates ────────────────────────────────────────────────────────────────────
export function gate(stage, id, items = loadAll()) {
  const fail = [];
  const it = items.get(id);
  if (!it) return [`${id} does not exist`];
  const st = it.fm.status;
  const need = (cond, msg) => { if (!cond) fail.push(msg); };
  const n = numOf(id);
  switch (`${stage}:${it.type}`) {
    case 'design:REQ':
      need(st === 'confirmed', `Gate 1: ${id} is "${st}", must be "confirmed" by the user`);
      break;
    case 'implement:TASK': {
      const d = items.get(it.fm.design);
      need(d, `${it.fm.design} missing`);
      need(d?.fm.status === 'approved', `Gate 2: ${it.fm.design} is "${d?.fm.status}", must be "approved" by the user`);
      need(['pending', 'in-progress'].includes(st), `${id} is "${st}" (expected pending or in-progress)`);
      for (const dep of list(it.fm.depends)) {
        const ds = items.get(dep)?.fm.status;
        need(TERMINAL_OK.TASK.includes(ds), `dependency ${dep} is "${ds ?? 'missing'}" (needs implemented/reviewed/done)`);
      }
      need(loadTiers().some((t) => t.name === it.fm.target), `target tier "${it.fm.target}" is not registered`);
      break;
    }
    case 'review:DESIGN':
      need(['draft', 'approved'].includes(st), `${id} is "${st}"`);
      need(tasksOf(items, n).length > 0, `${id} has no tasks yet`);
      break;
    case 'review:TASK':
      need(['implemented', 'reviewed'].includes(st), `${id} is "${st}", must be "implemented"`);
      break;
    case 'validate:TASK':
      need(st === 'reviewed', `Gate 3: ${id} is "${st}", must be "reviewed" (reviewer APPROVED)`);
      break;
    case 'validate:REQ': {
      need(st === 'confirmed', `${id} is "${st}", must be "confirmed"`);
      const ts = tasksOf(items, n);
      need(ts.length > 0, `${id} has no tasks`);
      for (const t of ts) need(t.fm.status === 'done', `${t.name} is "${t.fm.status}", must be "done"`);
      break;
    }
    default:
      fail.push(`unknown gate "${stage}" for ${it.type} (gates: design REQ · implement TASK · review DESIGN|TASK · validate TASK|REQ)`);
  }
  return fail;
}
function cmdGate([stage, id]) {
  if (!stage || !id) die('usage: gate <design|implement|review|validate> <ID>');
  const fail = gate(stage, id);
  if (fail.length) { console.log(`GATE FAIL ${stage} ${id}`); fail.forEach((f) => console.log(`  ✗ ${f}`)); process.exit(1); }
  console.log(`GATE PASS ${stage} ${id}`);
}
function cmdReady([designId]) {
  const items = loadAll();
  if (!designId) die('usage: ready DESIGN-XXX');
  for (const t of tasksOf(items, numOf(designId)))
    if (!gate('implement', t.name, items).length) console.log(`${t.name}\t${t.fm.target}\t${t.fm.title}`);
}

// ── lint ─────────────────────────────────────────────────────────────────────
export function lint(items = loadAll()) {
  const errors = [], warnings = [];
  const E = (it, m) => errors.push({ id: it.name, rel: it.rel, msg: m });
  const W = (it, m) => warnings.push({ id: it.name, rel: it.rel, msg: m });
  const tiers = loadTiers().map((t) => t.name);
  for (const it of items.values()) {
    const { fm, type, name } = it;
    if (!TYPES[type].re.test(name)) E(it, `bad file name for ${type}`);
    if (fm.id !== name) E(it, `frontmatter id "${fm.id}" ≠ file name`);
    for (const k of TYPES[type].required) if (!fm[k]) E(it, `missing "${k}"`);
    if (fm.status && !(fm.status in TRANSITIONS[type])) E(it, `invalid status "${fm.status}"`);
    if (fm.size && !SIZES.includes(fm.size.toUpperCase())) E(it, `invalid size "${fm.size}"`);
    const n = numOf(name);
    if (type === 'DESIGN') {
      const r = items.get(fm.req);
      if (!r) E(it, `req ${fm.req} not found`);
      else if (fm.status === 'approved' && !['confirmed', 'validated'].includes(r.fm.status)) E(it, `approved but ${fm.req} is "${r.fm.status}"`);
      if (fm.req && numOf(fm.req) !== n) E(it, `number mismatch with ${fm.req}`);
    }
    if (type === 'TASK') {
      const d = items.get(fm.design);
      if (!d) E(it, `design ${fm.design} not found`);
      if (fm.design && numOf(fm.design) !== n) E(it, `number mismatch with ${fm.design}`);
      if (!items.get(fm.req)) E(it, `req ${fm.req} not found`);
      if (d && !['pending', 'blocked'].includes(fm.status) && d.fm.status !== 'approved') E(it, `status "${fm.status}" but ${fm.design} is not approved (Gate 2)`);
      for (const dep of list(fm.depends)) if (!items.get(dep)) E(it, `depends on missing ${dep}`);
      if (fm.target && tiers.length && !tiers.includes(fm.target)) W(it, `target "${fm.target}" not a registered tier`);
      if (fm.status === 'done' && ['M', 'L'].includes((fm.size || '').toUpperCase()) && !items.get(name.replace('TASK', 'TEST'))) W(it, 'done without a test plan');
    }
    if (type === 'TEST' && !items.get(fm.task)) E(it, `task ${fm.task} not found`);
    if (type === 'REQ' && fm.status === 'validated') {
      const open = tasksOf(items, n).filter((t) => t.fm.status !== 'done');
      if (open.length) E(it, `validated but tasks not done: ${open.map((t) => t.name).join(', ')}`);
    }
  }
  return { errors, warnings };
}
function cmdLint() {
  const { errors, warnings } = lint();
  for (const e of errors) console.log(`ERROR ${e.rel}: ${e.msg}`);
  for (const w of warnings) console.log(`warn  ${w.rel}: ${w.msg}`);
  console.log(`${errors.length} error(s), ${warnings.length} warning(s)`);
  if (errors.length) process.exit(1);
}

// ── index (SPEC.md) ──────────────────────────────────────────────────────────
const link = (it) => `[${it.name}](${it.rel.replace(/^spec\//, '')})`;
function table(head, rows) {
  if (!rows.length) return `| ${head.join(' | ')} |\n|${head.map(() => '---').join('|')}|\n| _none_ |${' |'.repeat(head.length - 1)}\n`;
  return [`| ${head.join(' | ')} |`, `|${head.map(() => '---').join('|')}|`, ...rows.map((r) => `| ${r.join(' | ')} |`)].join('\n') + '\n';
}
export function index() {
  const items = loadAll();
  const reqs = byType(items, 'REQ'), designs = byType(items, 'DESIGN'), tasks = byType(items, 'TASK');
  const md = [
    `_Generated ${today()} — do not edit between the markers._\n\n`,
    '### Requirements\n', table(['ID', 'Title', 'Size', 'Status', 'Tasks done'], reqs.map((r) => {
      const ts = tasksOf(items, numOf(r.name));
      return [link(r), r.fm.title, r.fm.size || '', `\`${r.fm.status}\``, ts.length ? `${ts.filter((t) => t.fm.status === 'done').length}/${ts.length}` : '—'];
    })),
    '\n### Designs\n', table(['ID', 'REQ', 'Status'], designs.map((d) => [link(d), d.fm.req, `\`${d.fm.status}\``])),
    '\n### Tasks\n', table(['ID', 'Title', 'Target', 'Size', 'Depends', 'Status'], tasks.map((t) => [link(t), t.fm.title, t.fm.target, t.fm.size, list(t.fm.depends).join(', ') || '—', `\`${t.fm.status}\``])),
    '\n### Test plans\n', table(['ID', 'Task', 'Status'], byType(items, 'TEST').map((t) => [link(t), t.fm.task, `\`${t.fm.status}\``])),
    '\n### ADRs\n', table(['ID', 'Title', 'Status', 'Date'], byType(items, 'ADR').map((a) => [link(a), a.fm.title, `\`${a.fm.status}\``, a.fm.date])),
  ].join('');
  const specFile = path.join(SPEC, 'SPEC.md');
  const cur = fs.existsSync(specFile) ? fs.readFileSync(specFile, 'utf8') : '# Living Spec\n';
  const S = '<!-- AUTO-INDEX:START -->', E = '<!-- AUTO-INDEX:END -->';
  const block = `${S}\n${md}${E}`;
  const next = cur.includes(S) && cur.includes(E) ? cur.replace(new RegExp(`${S}[\\s\\S]*?${E}`), () => block) : `${cur.trimEnd()}\n\n${block}\n`;
  // Ignore the date line when deciding whether anything changed (avoids daily churn).
  const strip = (s) => s.replace(/_Generated \d{4}-\d{2}-\d{2}/, '');
  if (strip(next) !== strip(cur)) fs.writeFileSync(specFile, next);
}

// ── status / next actions ────────────────────────────────────────────────────
export function statusReport() {
  const items = loadAll();
  const count = (type) => {
    const xs = byType(items, type);
    const by = {};
    xs.forEach((x) => (by[x.fm.status] = (by[x.fm.status] || 0) + 1));
    return `${type} ${xs.length}${xs.length ? ` (${Object.entries(by).map(([k, v]) => `${v} ${k}`).join(', ')})` : ''}`;
  };
  const out = [`Spec: ${['REQ', 'DESIGN', 'TASK', 'ADR'].map(count).join(' · ')}`];
  const tiers = loadTiers();
  out.push(`Tiers: ${tiers.length ? tiers.map((t) => `${t.name} [${t.stack}]`).join(', ') : 'none registered — node scripts/tier.mjs add <name> --stack <stack>'}`);
  const active = byType(items, 'TASK').filter((t) => ['in-progress', 'blocked'].includes(t.fm.status));
  if (active.length) { out.push('Active:'); active.forEach((t) => out.push(`  ${t.name} [${t.fm.status}] ${t.fm.title} → ${t.fm.target}`)); }
  const next = [];
  for (const r of byType(items, 'REQ')) {
    const n = numOf(r.name), d = items.get(`DESIGN-${n}`), ts = tasksOf(items, n);
    if (r.fm.status === 'draft') next.push(`${r.name} is draft → answer open questions, confirm (Gate 1)`);
    else if (r.fm.status === 'confirmed' && !d) next.push(`/architect ${r.name}`);
    else if (r.fm.status === 'confirmed' && d?.fm.status === 'draft') next.push(`/review ${d.name}, then user approves (Gate 2)`);
    else if (r.fm.status === 'confirmed' && ts.length && ts.every((t) => t.fm.status === 'done')) next.push(`/validate ${r.name}`);
  }
  for (const t of byType(items, 'TASK')) {
    if (t.fm.status === 'implemented') next.push(`/review ${t.name}`);
    else if (t.fm.status === 'reviewed') next.push(`/validate ${t.name}`);
    else if (t.fm.status === 'in-progress') next.push(`continue /implement ${t.name}`);
    else if (t.fm.status === 'pending' && !gate('implement', t.name, items).length) next.push(`/implement ${t.name}`);
  }
  out.push(next.length ? `Next:\n${next.slice(0, 8).map((x) => `  - ${x}`).join('\n')}` : 'Next: nothing in flight — start with /feature "<desc>" or /spec-write');
  const { errors, warnings } = lint(items);
  out.push(`Lint: ${errors.length} error(s), ${warnings.length} warning(s)${errors.length ? ' — run node scripts/spec.mjs lint' : ''}`);
  return out.join('\n');
}

function cmdShow([id]) {
  const it = loadAll().get(id);
  if (!it) die(`${id} not found`);
  console.log(`${it.rel}\n${JSON.stringify(it.fm, null, 2)}`);
}

// ── cli ──────────────────────────────────────────────────────────────────────
const HELP = `spec.mjs — LAVIAN-BOT spec engine
  new req "<title>" [--size L] [--affects a,b] [--supersedes REQ-001]
  new design REQ-XXX
  new task DESIGN-XXX "<title>" --target <tier> [--size S] [--depends TASK-XXX-01,…]
  new test TASK-XXX-YY
  new adr "<title>" [--relates DESIGN-XXX]
  set <ID> <status> [--force]      enforce state machine
  gate <stage> <ID>                design REQ · implement TASK · review DESIGN|TASK · validate TASK|REQ
  ready DESIGN-XXX                 tasks whose implement gate passes
  show <ID>                        print frontmatter
  status                           summary + next actions
  lint                             validate all artifacts (exit 1 on errors)
  index                            regenerate SPEC.md tables`;
function die(msg) { console.error(msg); process.exit(1); }
function warn(msg) { console.error(`warn: ${msg}`); }
function parseArgs(argv) {
  const args = [], opts = {};
  for (let i = 0; i < argv.length; i++) {
    if (argv[i].startsWith('--')) { const k = argv[i].slice(2); const v = argv[i + 1]; if (v && !v.startsWith('--')) { opts[k] = v; i++; } else opts[k] = true; }
    else args.push(argv[i]);
  }
  return { args, opts };
}
function main() {
  const [cmd, ...rest] = process.argv.slice(2);
  const { args, opts } = parseArgs(rest);
  const cmds = { new: cmdNew, set: cmdSet, gate: cmdGate, ready: cmdReady, show: cmdShow, lint: cmdLint,
    index: () => { index(); console.log('SPEC.md index up to date'); }, status: () => console.log(statusReport()) };
  if (!cmds[cmd]) { console.log(HELP); process.exit(cmd && cmd !== 'help' ? 1 : 0); }
  cmds[cmd](args, opts);
}
if (process.argv[1] && path.resolve(process.argv[1]).toLowerCase() === fileURLToPath(import.meta.url).toLowerCase()) main();
