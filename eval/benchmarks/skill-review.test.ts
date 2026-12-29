import test from 'node:test';
import assert from 'node:assert/strict';
import { reviewItems } from '../../core/skills/skill-review.ts';
import { validateSkill } from '../../core/skills/skill-validate.ts';
import { detectSurface } from '../../core/skills/skill-review.ts';
import type { LLM } from '../../core/shared/types.ts';
import { calibrate, loadCases, report, scoreRun, summarize } from './skill-review.ts';
import type { CaseRun } from './skill-review.ts';

const cases = loadCases();

test('the labelled set: known ids, no item both a flaw and holding, format verdicts match the validator', () => {
  assert.ok(cases.length >= 10);
  assert.equal(new Set(cases.map((c) => c.id)).size, cases.length);
  for (const c of cases) {
    const surface = c.surface ?? detectSurface(c.skill);
    const ids = new Set(reviewItems(surface, Boolean(c.intent)).map((i) => i.id));
    for (const id of [...c.expect.flaws, ...c.expect.holds]) assert.ok(ids.has(id), `${c.id}: ${id}`);
    assert.ok(!c.expect.flaws.some((id) => c.expect.holds.includes(id)), c.id);
    const check = validateSkill(c.skill, surface, Object.keys(c.files ?? {}));
    assert.equal(check.valid, c.expect.verdict !== 'reject', `${c.id}: ${check.errors.join('; ')}`);
    assert.equal(check.leftovers.length, 0, c.id);
  }
  assert.ok(cases.some((c) => c.id.startsWith('good-')) && cases.some((c) => c.id.startsWith('bad-')));
});

/** A model that marks exactly what the labels say: every flaw fails, everything else passes. */
const oracle = (flaws: Set<string>): LLM => async (prompt) => {
  const ids = [...prompt.matchAll(/^\d+\. \[([^\]]+)\]/gm)].map((m) => m[1]);
  return JSON.stringify({ results: ids.map((id) => ({ id, status: flaws.has(id) ? 'fail' : 'pass', quote: '', reason: 'seen', fix: '' })) });
};

test('marks that follow the labels give the expected verdict for every case', async () => {
  for (const c of cases) {
    const runs = await calibrate([c], oracle(new Set(c.expect.flaws)));
    assert.equal(runs[0].error, undefined, c.id);
    assert.equal(runs[0].verdict, c.expect.verdict, c.id);
  }
});

test('precision, recall, verdicts and flips are counted from the labelled marks', async () => {
  const perfect = await calibrate(cases, async (prompt) => {
    const c = cases.find((x) => prompt.includes(x.skill.trim()) && (!x.intent || prompt.includes(x.intent)))!;
    return oracle(new Set(c.expect.flaws))(prompt);
  });
  const s = summarize(cases, perfect);
  assert.equal(s.verdictAccuracy, 1);
  assert.deepEqual([s.required.precision, s.required.recall, s.advice.precision, s.advice.recall], [1, 1, 1, 1]);
  assert.equal(s.flipRate, null, 'one run per case: nothing to compare');

  const allFail = await calibrate(cases.slice(0, 1), async (prompt) => oracle(new Set(prompt.match(/\[[^\]]+\]/g)!.map((x) => x.slice(1, -1))))(prompt), 2);
  const sum = summarize(cases, allFail);
  assert.equal(sum.required.precision, 0, 'a clean skill marked all fail: only false alarms');
  assert.equal(sum.flipRate, 0, 'the same marks twice');
  assert.match(report(sum), /Items it got wrong/);
});

test('a missed flaw, a false alarm and a flip between repeats are each counted', () => {
  const c = cases.find((x) => x.id === 'bad-secret')!;
  const finding = (id: string, status: 'pass' | 'fail' | 'unchecked', severity: 'required' | 'advice' = 'required') =>
    ({ id, text: id, severity, status, quote: '', reason: '', fix: '' });
  const all = [...c.expect.flaws, ...c.expect.holds];
  const run1 = scoreRun(c, all.map((id) => finding(id, id === 'rule:no-secrets' ? 'unchecked' : id === 'rule:name-format' ? 'fail' : 'pass')), 'revise', 1);
  const run2 = scoreRun(c, all.map((id) => finding(id, id === 'rule:no-secrets' ? 'fail' : 'pass')), 'revise', 2);
  assert.deepEqual(run1.marks.map((m) => m.outcome), ['fn', 'fp', 'tn', 'tn']);
  const s = summarize([c], [run1, run2]);
  assert.deepEqual(s.misses, [{ id: 'rule:name-format', missed: 0, falseAlarms: 1 }, { id: 'rule:no-secrets', missed: 1, falseAlarms: 0 }]);
  assert.equal(s.flipRate, 2 / 4, 'two of four items changed between runs');
  assert.throws(() => scoreRun(c, [], 'revise'), /not an item the review marks/);
  const failed: CaseRun = { id: c.id, run: 3, verdict: 'reject', verdictHit: false, marks: [], statuses: {}, error: 'down' };
  assert.equal(summarize([c], [run2, failed]).failedRuns, 1);
});
