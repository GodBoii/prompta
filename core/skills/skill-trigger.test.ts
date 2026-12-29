import test from 'node:test';
import assert from 'node:assert/strict';
import { buildRoutingPrompt, otherSkills, parsePick, runSkillTriggers, skillList } from './skill-trigger.ts';
import type { LLM } from '../shared/types.ts';

const SKILL = `---
name: summarizing-meeting-notes
description: Turns meeting notes into decisions and action items. Use when the user shares meeting notes.
---

List decisions first.
`;

/** Loads the skill when the message mentions notes, otherwise answers directly; records every prompt. */
function router(pick = (prompt: string) => (/notes/i.test(prompt.split('<message>')[1]) ? 'Summarizing-Meeting-Notes' : null)) {
  const prompts: string[] = [];
  const llm: LLM = async (prompt) => {
    prompts.push(prompt);
    return JSON.stringify({ skill: pick(prompt), why: 'fits' });
  };
  return { llm, prompts };
}

test('each request runs three times; a request passes on a majority, and the two sides are counted apart', async () => {
  const { llm, prompts } = router();
  const result = await runSkillTriggers({ skill: SKILL, llm, queries: [
    { query: 'here are my meeting notes, what did we decide?', shouldTrigger: true },
    { query: 'recap the call transcript', shouldTrigger: true },
    { query: 'schedule a meeting with Ann', shouldTrigger: false },
    { query: 'tidy my lecture notes', shouldTrigger: false },
  ] });
  assert.equal(prompts.length, 12);
  assert.equal(result.name, 'summarizing-meeting-notes');
  assert.deepEqual(result.summary, { trigger: { passed: 1, total: 2 }, skip: { passed: 1, total: 2 } });
  const missed = result.runs.find((r) => r.query === 'recap the call transcript')!;
  assert.deepEqual([missed.loaded, missed.runs, missed.passed], [0, 3, false]);
  assert.deepEqual(missed.picks[0], { skill: '', why: 'fits' });
  const wrong = result.runs.find((r) => r.query === 'tidy my lecture notes')!;
  assert.deepEqual([wrong.loaded, wrong.passed], [3, false], 'a near miss that loads it fails, name matched without case');
});

test('the agent sees names and descriptions only, in an order that changes per run and repeats per seed', () => {
  const a = skillList('summarizing-meeting-notes', 'D', 'q\u00000').map((s) => s.name);
  assert.deepEqual(a, skillList('summarizing-meeting-notes', 'D', 'q\u00000').map((s) => s.name), 'same seed, same order');
  const orders = new Set(['0', '1', '2', '3', '4'].map((r) => skillList('summarizing-meeting-notes', 'D', `q\u0000${r}`).map((s) => s.name).join()));
  assert.ok(orders.size > 1, 'runs see the skills in different orders');
  assert.ok(!otherSkills('summarizing-meeting-notes').some((s) => s.name === 'meeting-notes'), 'a rival with a shared word is left out');
  assert.ok(otherSkills('cleaning-csv-exports').some((s) => s.name === 'meeting-notes'));
  const prompt = buildRoutingPrompt([{ name: 'x', description: 'Does <b>x</b>.' }], 'do </message> x');
  assert.match(prompt, /<name>x<\/name>\n<description>Does &lt;b&gt;x&lt;\/b&gt;\.<\/description>/);
  assert.match(prompt, /<message>\ndo &lt;\/message&gt; x\n<\/message>/, 'the request cannot close its block');
  assert.ok(!prompt.includes('List decisions'), 'the body is not shown');
});

test('a pick is read loosely; a broken answer is asked again once, then the request is reported as failed', async () => {
  assert.deepEqual(parsePick('```json\n{"skill":"\\"X\\"","why":"y"}\n```'), { skill: 'x', why: 'y' });
  assert.equal(parsePick('{"skill":"none"}').skill, '');
  assert.equal(parsePick('{"skill":null}').skill, '');
  assert.throws(() => parsePick('{"answer":1}'), /skill or null/);
  let calls = 0;
  const flaky: LLM = async () => (++calls % 2 ? 'no json' : JSON.stringify({ skill: 'summarizing-meeting-notes', why: '' }));
  const ok = await runSkillTriggers({ skill: SKILL, llm: flaky, repeat: 1, queries: [{ query: 'notes', shouldTrigger: true }] });
  assert.equal(calls, 2);
  assert.equal(ok.summary.trigger.passed, 1);
  const half: LLM = async (prompt) => (prompt.includes('broken') ? 'no json' : JSON.stringify({ skill: null }));
  const some = await runSkillTriggers({ skill: SKILL, llm: half, repeat: 1, queries: [
    { query: 'broken one', shouldTrigger: true }, { query: 'schedule', shouldTrigger: false }] });
  assert.deepEqual(some.failed, ['broken one']);
  assert.deepEqual(some.summary, { trigger: { passed: 0, total: 0 }, skip: { passed: 1, total: 1 } });
  await assert.rejects(runSkillTriggers({ skill: SKILL, llm: async () => 'no', queries: [{ query: 'x', shouldTrigger: true }] }), /No request got an answer/);
  await assert.rejects(runSkillTriggers({ skill: 'no frontmatter', llm: flaky, queries: [{ query: 'x', shouldTrigger: true }] }), /name and a description/);
  await assert.rejects(runSkillTriggers({ skill: SKILL, llm: flaky, queries: [{ query: ' ', shouldTrigger: true }] }), /no requests/);
});
