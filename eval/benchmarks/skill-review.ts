import { readFileSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

import { settleWithLimit } from '../../core/shared/limit.ts';
import { createLLMFromEnv } from '../../core/providers/llm.ts';
import type { Provider } from '../../core/providers/llm.ts';
import { reviewSkill } from '../../core/skills/skill-review.ts';
import type { FindingStatus, ReviewFinding, ReviewVerdict } from '../../core/skills/skill-review.ts';
import type { SkillSurface } from '../../core/skills/skill-rules.ts';
import type { LLM } from '../../core/shared/types.ts';

/** Calibrates the skill check (core/skills/skill-review.ts) on labelled skills (data/skill-review.json): each case says
 *  which items must fail (its flaws) and which must not (its holds). An item that is neither is not scored: the
 *  labels cover only what is certain. Reports precision and recall of "fail" on the labelled items, split into
 *  required items and advice, the share of right verdicts, and, over repeats, how often an item's mark changes.
 *
 *  Run: node eval/benchmarks/skill-review.ts --provider ollama --model deepseek-v4.1-flash:cloud --repeat 3 [--ids a,b] [--out r.json]
 */

const root = join(dirname(fileURLToPath(import.meta.url)), '../..');

export interface ReviewCase {
  id: string;
  note: string;
  skill: string;
  files?: Record<string, string>;
  intent?: string;
  surface?: SkillSurface;
  expect: { verdict: ReviewVerdict; flaws: string[]; holds: string[] };
}

export type Outcome = 'tp' | 'fn' | 'fp' | 'tn';
export interface Mark {
  id: string;
  label: 'flaw' | 'holds';
  required: boolean;
  status: FindingStatus;
  outcome: Outcome;
  /** The model's reason and quote, to see why a mark went wrong. */
  reason: string;
  quote: string;
}
export interface CaseRun {
  id: string;
  run: number;
  verdict: ReviewVerdict;
  verdictHit: boolean;
  marks: Mark[];
  /** Every item's status, scored or not: what the flip rate is computed over. */
  statuses: Record<string, FindingStatus>;
  error?: string;
}

export function loadCases(path = join(root, 'eval/datasets/skill-review.json')): ReviewCase[] {
  return (JSON.parse(readFileSync(path, 'utf8')) as { cases: ReviewCase[] }).cases;
}

/** A labelled item scored: a flaw marked "fail" is found (tp), anything else is missed (fn); an item that holds
 *  marked "fail" is a false alarm (fp). "unchecked" counts as not failed, so a model that marks nothing is caught
 *  by recall. An id the review did not mark (a wrong label) throws. */
export function scoreRun(c: ReviewCase, findings: ReviewFinding[], verdict: ReviewVerdict, run = 1): CaseRun {
  const byId = new Map(findings.map((f) => [f.id, f]));
  const label = (id: string, kind: 'flaw' | 'holds'): Mark => {
    const f = byId.get(id);
    if (!f) throw new Error(`${c.id}: "${id}" is not an item the review marks`);
    const failed = f.status === 'fail';
    const outcome: Outcome = kind === 'flaw' ? (failed ? 'tp' : 'fn') : (failed ? 'fp' : 'tn');
    return { id, label: kind, required: f.severity === 'required', status: f.status, outcome, reason: f.reason, quote: f.quote };
  };
  return {
    id: c.id, run, verdict, verdictHit: verdict === c.expect.verdict,
    marks: [...c.expect.flaws.map((id) => label(id, 'flaw')), ...c.expect.holds.map((id) => label(id, 'holds'))],
    statuses: Object.fromEntries(findings.map((f) => [f.id, f.status])),
  };
}

export interface Rates { tp: number; fp: number; fn: number; tn: number; precision: number | null; recall: number | null }

function rates(marks: Mark[]): Rates {
  const n = (o: Outcome) => marks.filter((m) => m.outcome === o).length;
  const tp = n('tp'), fp = n('fp'), fn = n('fn'), tn = n('tn');
  return { tp, fp, fn, tn, precision: tp + fp ? tp / (tp + fp) : null, recall: tp + fn ? tp / (tp + fn) : null };
}

export interface Summary {
  runs: number;
  failedRuns: number;
  verdictAccuracy: number | null;
  required: Rates;
  advice: Rates;
  /** Share of (case, item) pairs whose mark differs between repeats; null with one run per case. */
  flipRate: number | null;
  /** Labelled items the check got wrong most often: missed flaws and false alarms. */
  misses: { id: string; missed: number; falseAlarms: number }[];
  verdictMisses: { id: string; expected: ReviewVerdict; got: ReviewVerdict[] }[];
}

export function summarize(cases: ReviewCase[], runs: CaseRun[]): Summary {
  const ok = runs.filter((r) => !r.error);
  const marks = ok.flatMap((r) => r.marks);
  const pairs = new Map<string, Set<FindingStatus>>();
  const repeated = new Set(ok.map((r) => r.id).filter((id, i, all) => all.indexOf(id) !== i));
  for (const r of ok) {
    if (!repeated.has(r.id)) continue;
    for (const [item, status] of Object.entries(r.statuses)) {
      const key = `${r.id}\u0000${item}`;
      pairs.set(key, (pairs.get(key) ?? new Set()).add(status));
    }
  }
  const counts = new Map<string, { missed: number; falseAlarms: number }>();
  for (const m of marks) {
    const entry = counts.get(m.id) ?? { missed: 0, falseAlarms: 0 };
    if (m.outcome === 'fn') entry.missed++;
    if (m.outcome === 'fp') entry.falseAlarms++;
    counts.set(m.id, entry);
  }
  const misses = [...counts].map(([id, c]) => ({ id, ...c }))
    .filter((m) => m.missed || m.falseAlarms)
    .sort((a, b) => b.missed + b.falseAlarms - (a.missed + a.falseAlarms) || a.id.localeCompare(b.id));
  const verdictMisses = cases.flatMap((c) => {
    const got = ok.filter((r) => r.id === c.id).map((r) => r.verdict);
    return got.some((v) => v !== c.expect.verdict) ? [{ id: c.id, expected: c.expect.verdict, got }] : [];
  });
  return {
    runs: runs.length,
    failedRuns: runs.length - ok.length,
    verdictAccuracy: ok.length ? ok.filter((r) => r.verdictHit).length / ok.length : null,
    required: rates(marks.filter((m) => m.required)),
    advice: rates(marks.filter((m) => !m.required)),
    flipRate: pairs.size ? [...pairs.values()].filter((s) => s.size > 1).length / pairs.size : null,
    misses,
    verdictMisses,
  };
}

const pct = (x: number | null) => (x === null ? '—' : `${Math.round(x * 100)}%`);

export function report(s: Summary): string {
  const line = (name: string, r: Rates) =>
    `${name.padEnd(9)} precision ${pct(r.precision).padStart(4)}  recall ${pct(r.recall).padStart(4)}  (tp ${r.tp}, fp ${r.fp}, fn ${r.fn}, tn ${r.tn})`;
  const out = [
    `Runs: ${s.runs}${s.failedRuns ? `, ${s.failedRuns} failed` : ''}`,
    `Verdict right: ${pct(s.verdictAccuracy)}`,
    line('Required', s.required),
    line('Advice', s.advice),
    `Marks that change between repeats: ${pct(s.flipRate)}`,
  ];
  if (s.verdictMisses.length) {
    out.push('', 'Wrong verdicts:', ...s.verdictMisses.map((v) => `  ${v.id}: expected ${v.expected}, got ${v.got.join(', ')}`));
  }
  if (s.misses.length) {
    out.push('', 'Items it got wrong (missed flaw / false alarm):', ...s.misses.map((m) => `  ${m.id}: ${m.missed} / ${m.falseAlarms}`));
  }
  return out.join('\n');
}

/** Each case `repeat` times, three at a time; a failed review is kept as a failed run, not a crash. */
export async function calibrate(cases: ReviewCase[], llm: LLM, repeat = 1, onDone?: (r: CaseRun) => void): Promise<CaseRun[]> {
  const jobs = cases.flatMap((c) => Array.from({ length: repeat }, (_, i) => ({ c, run: i + 1 })));
  const settled = await settleWithLimit(jobs, 3, async ({ c, run }) => {
    let result: CaseRun;
    try {
      const review = await reviewSkill({ skill: c.skill, files: c.files, intent: c.intent, surface: c.surface, llm });
      result = scoreRun(c, review.findings, review.verdict, run);
    } catch (e) {
      result = { id: c.id, run, verdict: 'reject', verdictHit: false, marks: [], statuses: {}, error: String((e as Error).message ?? e) };
    }
    onDone?.(result);
    return result;
  });
  return settled.map((s) => (s as PromiseFulfilledResult<CaseRun>).value);
}

async function main() {
  const argv = process.argv.slice(2);
  const arg = (name: string) => {
    const i = argv.indexOf(`--${name}`);
    return i >= 0 ? argv[i + 1] : undefined;
  };
  const provider = (arg('provider') ?? 'ollama') as Provider;
  const model = arg('model');
  if (!model) throw new Error('--model is required');
  const repeat = Math.max(1, Number(arg('repeat') ?? 1));
  const ids = arg('ids')?.split(',');
  const cases = loadCases().filter((c) => !ids || ids.includes(c.id));
  const llm = createLLMFromEnv(provider, model, process.env);
  const runs = await calibrate(cases, llm, repeat, (r) => {
    process.stderr.write(`${r.id} #${r.run}: ${r.error ? `failed: ${r.error}` : `${r.verdict}${r.verdictHit ? '' : ' (wrong)'}`}\n`);
  });
  const summary = summarize(cases, runs);
  console.log(`\n${provider}/${model}, ${cases.length} cases × ${repeat}\n${report(summary)}`);
  const out = arg('out');
  if (out) writeFileSync(out, JSON.stringify({ provider, model, repeat, summary, runs }, null, 2));
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  main().catch((e) => {
    console.error(e);
    process.exit(1);
  });
}
