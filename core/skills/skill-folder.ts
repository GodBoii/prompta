import { lstatSync, openSync, readdirSync, readFileSync, readSync, closeSync, statSync } from 'node:fs';
import { basename, extname, isAbsolute, join, relative, sep } from 'node:path';

/** A skill's folder as the check reads it: SKILL.md and the text files next to it. The bridge gets the files from
 *  the app; the MCP server reads them from disk here, skipping what the app's folder drop skips
 *  (apps/desktop/attachments.py): dependencies, build output, lock files, binaries and files that usually hold secrets,
 *  so a key in .env never reaches the model. Symlinks are not followed. */

/** A path inside the skill folder: relative, forward slashes, no part that starts with a dot (so no ..). */
export const SKILL_FOLDER_PATH = /^(?:[\w-][\w.-]*\/)*[\w-][\w.-]*$/;
export const MAX_REVIEW_FILES = 64;
/** At most this much text per file is read. */
export const MAX_FILE_INPUT = 1_000_000;
const MAX_CANDIDATES = 5_000;

// apps/desktop/attachments.py SKIP_DIRS, LOCK_FILES, BINARY_SUFFIXES, SECRET_SUFFIXES, SAFE_ENV.
const SKIP_DIRS = new Set(['node_modules', 'dist', 'build', 'out', 'target', 'coverage', 'venv', '__pycache__', 'vendor', 'Pods', 'DerivedData']);
const LOCK_FILES = new Set(['package-lock.json', 'yarn.lock', 'pnpm-lock.yaml', 'poetry.lock', 'Cargo.lock', 'uv.lock', 'Gemfile.lock', 'composer.lock', 'Pipfile.lock', 'go.sum']);
const BINARY_SUFFIXES = new Set([
  '.png', '.jpg', '.jpeg', '.gif', '.webp', '.ico', '.icns', '.bmp', '.tiff', '.heic', '.psd',
  '.mp3', '.wav', '.flac', '.ogg', '.m4a', '.mp4', '.mov', '.avi', '.mkv', '.webm',
  '.zip', '.gz', '.tgz', '.bz2', '.xz', '.7z', '.rar', '.tar', '.dmg', '.pkg', '.iso',
  '.pdf', '.doc', '.docx', '.xls', '.xlsx', '.ppt', '.pptx', '.woff', '.woff2', '.ttf', '.otf', '.eot',
  '.so', '.dylib', '.dll', '.exe', '.o', '.a', '.class', '.jar', '.pyc', '.wasm', '.bin',
  '.sqlite', '.sqlite3', '.db', '.npy', '.npz', '.pt', '.pth', '.onnx', '.safetensors', '.gguf', '.parquet',
]);
const SECRET_SUFFIXES = new Set(['.pem', '.key', '.p12', '.pfx', '.keystore', '.jks', '.crt', '.der']);
const SAFE_ENV = new Set(['.env.example', '.env.sample', '.env.template', '.env.dist']);
const SECRET_NAMES = new Set(['credentials', 'credentials.json', '.netrc', '.npmrc', '.pypirc']);

/** The files of a skill folder by path, as the app sends them; a path outside the folder, SKILL.md itself or a
 *  non-text value is dropped. */
export function folderFiles(value: unknown): Record<string, string> {
  const files: Record<string, string> = {};
  if (!value || typeof value !== 'object') return files;
  for (const [path, text] of Object.entries(value as Record<string, unknown>)) {
    if (Object.keys(files).length >= MAX_REVIEW_FILES) break;
    if (typeof text === 'string' && path !== 'SKILL.md' && SKILL_FOLDER_PATH.test(path)) files[path] = text.slice(0, MAX_FILE_INPUT);
  }
  return files;
}

export function mayHoldSecrets(name: string): boolean {
  const lower = name.toLowerCase();
  if (lower.startsWith('.env')) return !SAFE_ENV.has(lower);
  return SECRET_SUFFIXES.has(extname(lower)) || /^id_(rsa|ed25519|ecdsa|dsa)/.test(lower) || SECRET_NAMES.has(lower);
}

/** The file as text, or undefined when its first block has a NUL byte (an image, an archive, a build). */
function readText(path: string): string | undefined {
  const fd = openSync(path, 'r');
  try {
    const head = Buffer.alloc(8192);
    const n = readSync(fd, head, 0, head.length, 0);
    if (head.subarray(0, n).includes(0)) return undefined;
  } finally {
    closeSync(fd);
  }
  return readFileSync(path, 'utf8').slice(0, MAX_FILE_INPUT);
}

export interface SkillFolder {
  folder: string;
  skill: string;
  files: Record<string, string>;
  /** Left out, so the check never saw them: files that may hold secrets, binaries, and files past the cap. */
  skipped: { secrets: number; binaries: number; overCap: number };
}

/** Reads a skill from disk: `path` is its SKILL.md or the folder that holds it, absolute. */
export function readSkillFolder(path: string): SkillFolder {
  if (!isAbsolute(path)) throw new Error(`"path" must be absolute (got "${path}").`);
  let stat;
  try { stat = statSync(path); } catch { throw new Error(`Nothing at "${path}".`); }
  const folder = stat.isDirectory() ? path : join(path, '..');
  const skillPath = stat.isDirectory() ? join(path, 'SKILL.md') : path;
  if (!stat.isDirectory() && basename(path) !== 'SKILL.md') throw new Error(`"path" must be a SKILL.md or the folder that holds it (got "${path}").`);
  let skill: string;
  try {
    skill = readFileSync(skillPath, 'utf8').slice(0, MAX_FILE_INPUT);
  } catch {
    const nested = stat.isDirectory() ? nestedSkills(path) : [];
    throw new Error(nested.length
      ? `No SKILL.md in "${path}"; it holds several skills. Point "path" at one of them: ${nested.slice(0, 5).join(', ')}.`
      : `No SKILL.md in "${path}".`);
  }
  const candidates: string[] = [];
  const walk = (dir: string) => {
    let entries;
    try { entries = readdirSync(dir, { withFileTypes: true }); } catch { return; }
    for (const e of entries.sort((a, b) => a.name.localeCompare(b.name))) {
      if (candidates.length >= MAX_CANDIDATES) return;
      const full = join(dir, e.name);
      if (e.isSymbolicLink()) continue;
      if (e.isDirectory()) {
        if (!SKIP_DIRS.has(e.name) && !e.name.startsWith('.')) walk(full);
      } else if (e.isFile()) {
        candidates.push(full);
      }
    }
  };
  walk(folder);
  const files: Record<string, string> = {};
  const skipped = { secrets: 0, binaries: 0, overCap: 0 };
  // Shallow first, as the app does: past the cap the top files are kept, not the first ones of a deep folder.
  const rel = (p: string) => relative(folder, p).split(sep).join('/');
  for (const full of candidates.sort((a, b) => rel(a).split('/').length - rel(b).split('/').length || rel(a).localeCompare(rel(b)))) {
    const path = rel(full);
    const name = basename(full);
    if (path === 'SKILL.md' || LOCK_FILES.has(name)) continue;
    if (mayHoldSecrets(name)) { skipped.secrets++; continue; }
    if (BINARY_SUFFIXES.has(extname(name).toLowerCase())) { skipped.binaries++; continue; }
    if (!SKILL_FOLDER_PATH.test(path)) continue;
    if (Object.keys(files).length >= MAX_REVIEW_FILES) { skipped.overCap++; continue; }
    let text: string | undefined;
    try { text = lstatSync(full).isFile() ? readText(full) : undefined; } catch { text = undefined; }
    if (text === undefined) { skipped.binaries++; continue; }
    files[path] = text;
  }
  return { folder, skill, files, skipped };
}

/** SKILL.md files one or two levels down (skills/<name>/SKILL.md), for a path that points at a plugin or repo. */
function nestedSkills(dir: string): string[] {
  const found: string[] = [];
  const look = (d: string, depth: number) => {
    let entries;
    try { entries = readdirSync(d, { withFileTypes: true }); } catch { return; }
    for (const e of entries) {
      if (!e.isDirectory() || e.isSymbolicLink() || e.name.startsWith('.') || SKIP_DIRS.has(e.name)) continue;
      const sub = join(d, e.name);
      try { if (statSync(join(sub, 'SKILL.md')).isFile()) found.push(sub); } catch { if (depth < 2) look(sub, depth + 1); }
    }
  };
  look(dir, 1);
  return found.sort();
}
