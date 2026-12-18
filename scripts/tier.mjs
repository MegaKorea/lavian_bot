#!/usr/bin/env node
// tier.mjs — tier registry + submodule operations for the LAVIAN-BOT agent-team.
// A "tier" is an app component (bot core, admin web, worker…) living in its own folder,
// usually a git submodule. Registry: .claude/tiers.json (read by hooks, spec engine and skills).
import fs from 'node:fs';
import path from 'node:path';
import { execFileSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const FILE = path.join(ROOT, '.claude', 'tiers.json');
const STACKS = path.join(ROOT, '.claude', 'stacks');

const load = () => { try { return JSON.parse(fs.readFileSync(FILE, 'utf8')); } catch { return { tiers: [] }; } };
const save = (reg) => fs.writeFileSync(FILE, JSON.stringify(reg, null, 2) + '\n');
const git = (args, cwd = ROOT, quiet = false) =>
  execFileSync('git', args, { cwd, stdio: quiet ? ['ignore', 'pipe', 'pipe'] : 'inherit', encoding: 'utf8' });
const die = (m) => { console.error(m); process.exit(1); };
const stacks = () => fs.readdirSync(STACKS).filter((f) => f.endsWith('.md') && !f.startsWith('_')).map((f) => f.slice(0, -3));

function parse(argv) {
  const args = [], opts = {};
  for (let i = 0; i < argv.length; i++) {
    if (argv[i].startsWith('--')) { const v = argv[i + 1]; if (v && !v.startsWith('--')) { opts[argv[i].slice(2)] = v; i++; } else opts[argv[i].slice(2)] = true; }
    else args.push(argv[i]);
  }
  return { args, opts };
}

function add([name], opts) {
  if (!name || !opts.stack) die(`usage: add <name> --stack <${stacks().join('|')}> [--repo <git-url>] [--path <dir>] [--branch main]`);
  if (!/^[a-z0-9][a-z0-9-]*$/.test(name)) die('tier name: lowercase letters, digits, dashes');
  if (!stacks().includes(opts.stack)) die(`unknown stack "${opts.stack}". Available: ${stacks().join(', ')} (add one from .claude/stacks/_TEMPLATE.md)`);
  const reg = load();
  if (reg.tiers.some((t) => t.name === name)) die(`tier ${name} already registered`);
  const dir = opts.path || name;
  if (opts.repo) {
    git(['submodule', 'add', ...(opts.branch ? ['-b', opts.branch] : []), opts.repo, dir]);
  } else {
    fs.mkdirSync(path.join(ROOT, dir), { recursive: true });
    if (opts['git-init'] && !fs.existsSync(path.join(ROOT, dir, '.git'))) git(['init', '-b', opts.branch || 'main'], path.join(ROOT, dir));
  }
  reg.tiers.push({ name, path: dir.replace(/\\/g, '/'), stack: opts.stack, repo: opts.repo || '', kind: opts.repo ? 'submodule' : 'folder' });
  save(reg);
  console.log(`registered ${name} → ${dir} [${opts.stack}${opts.repo ? ', submodule' : ', folder'}]`);
  console.log('Remember to update the Tiers table in CLAUDE.md.');
}

function remove([name]) {
  const reg = load();
  const t = reg.tiers.find((x) => x.name === name);
  if (!t) die(`no tier ${name}`);
  reg.tiers = reg.tiers.filter((x) => x.name !== name);
  save(reg);
  console.log(`unregistered ${name}. Files untouched.`);
  if (t.kind === 'submodule') console.log(`To remove the submodule too (destructive, do it yourself):\n  git submodule deinit -f ${t.path} && git rm -f ${t.path}`);
}

function list() {
  const { tiers } = load();
  if (!tiers.length) return console.log('no tiers registered');
  for (const t of tiers) console.log(`${t.name}\t${t.path}\t${t.stack}\t${t.kind}\t${t.repo}`);
}

function status() {
  const { tiers } = load();
  const show = (label, cwd) => {
    try { console.log(`── ${label}\n${git(['status', '-sb', '--ignore-submodules=dirty'], cwd, true).trim()}`); }
    catch { console.log(`── ${label}\n(not a git repo)`); }
  };
  show('super-repo', ROOT);
  for (const t of tiers) show(t.name, path.join(ROOT, t.path));
}

function sync() {
  try { git(['-c', 'submodule.recurse=false', 'pull', '--ff-only']); } catch { console.error('super-repo pull skipped/failed (no remote? diverged?)'); }
  if (fs.existsSync(path.join(ROOT, '.gitmodules'))) git(['submodule', 'update', '--init', '--recursive']);
}

function checkout([branch = 'main']) {
  const { tiers } = load();
  const run = (label, cwd) => {
    try { git(['checkout', branch], cwd); git(['pull', '--ff-only'], cwd); }
    catch { console.error(`${label}: checkout/pull ${branch} failed — resolve manually (stash, don't discard)`); }
  };
  run('super-repo', ROOT);
  for (const t of tiers.filter((t) => t.kind === 'submodule')) run(t.name, path.join(ROOT, t.path));
}

const HELP = `tier.mjs — LAVIAN-BOT tier registry
  add <name> --stack <stack> [--repo <git-url>] [--path <dir>] [--branch main] [--git-init]
  remove <name>            unregister (never deletes files)
  list                     registered tiers
  status                   git status of super-repo + every tier
  sync                     ff-only pull + submodule update --init --recursive
  checkout [branch]        checkout + ff-only pull on super-repo and every submodule tier`;

const [cmd, ...rest] = process.argv.slice(2);
const { args, opts } = parse(rest);
const cmds = { add, remove, list, status, sync, checkout };
if (!cmds[cmd]) { console.log(HELP); process.exit(cmd && cmd !== 'help' ? 1 : 0); }
cmds[cmd](args, opts);
