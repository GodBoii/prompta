import test from 'node:test';
import assert from 'node:assert/strict';
import { buildFixPrompt, fixSkill } from './skill-fix.ts';
import { runSkillEvals } from './skill-eval.ts';
import type { LLM } from '../shared/types.ts';

const SKILL = `---
name: summarizing-meetings
description: Summarizes meeting notes.
---

# Summarizing meetings

List every decision first.
`;
const FIXED = SKILL.replace('Summarizes meeting notes.', 'Summarizes meeting notes into decisions. Use when the user shares meeting notes.');
const problem = { id: 'rule:description-what-when', text: 'Say what it does and when to use it.', quote: 'Summarizes meeting notes.', fix: 'Add when to use it.' };

test('the problems go to the model with the file; the answer is checked and returned as a proposal', async () => {
  const prompts: string[] = [];
  const llm: LLM = async (prompt) => {
    prompts.push(prompt);
    return '```markdown\n' + FIXED + '```';
  };
  const result = await fixSkill({ skill: SKILL, files: { 'references/a.md': '# A' }, problems: [problem, { text: '  ' }], intent: 'decision logs', llm });
  assert.equal(prompts.length, 1);
  assert.equal(result.skill, FIXED, 'the fence is taken off');
  assert.equal(result.changed, true);
  assert.equal(result.repaired, false);
  assert.equal(result.check.valid, true);
  assert.deepEqual(result.problems, [problem], 'an empty problem is not sent');
  assert.match(prompts[0], /1\. \[rule:description-what-when\] Say what it does and when to use it\.\n {3}Where: "Summarizes meeting notes\."\n {3}Change: Add when to use it\./);
  assert.match(prompts[0], /Files in its folder \(they stay as they are; SKILL\.md may point to them\): references\/a\.md/);
  assert.match(prompts[0], /in its author's words: "decision logs"/);
  assert.match(prompts[0], /<skill>\n---\nname: summarizing-meetings/);
});

test('an answer that breaks the format is repaired once; the same file back is "not changed"', async () => {
  let calls = 0;
  const broken: LLM = async () => (++calls === 1 ? 'Here is the fixed file: no frontmatter' : FIXED);
  const repaired = await fixSkill({ skill: SKILL, problems: [problem], llm: broken });
  assert.equal(calls, 2);
  assert.equal(repaired.repaired, true);
  assert.equal(repaired.check.valid, true);
  const same = await fixSkill({ skill: SKILL, problems: [problem], llm: async () => SKILL });
  assert.equal(same.changed, false);
  await assert.rejects(fixSkill({ skill: SKILL, problems: [], llm: broken }), /nothing to fix/);
  await assert.rejects(fixSkill({ skill: ' ', problems: [problem], llm: broken }), /no SKILL\.md/);
});

test('a format note without an id is sent as it is', () => {
  const prompt = buildFixPrompt(SKILL, [{ text: 'Unfilled template lines: "TODO".' }]);
  assert.match(prompt, /Problems:\n1\. Unfilled template lines: "TODO"\.\n\n/);
  assert.ok(!prompt.includes('Files in its folder'));
});

test('after a fix the second side runs with the old skill, not without one', async () => {
  const prompts: string[] = [];
  const llm: LLM = async (prompt) => {
    prompts.push(prompt);
    if (prompt.startsWith('Grade')) return JSON.stringify({ results: [{ passed: prompt.includes('NEW'), evidence: 'seen' }] });
    return prompt.includes('Use when the user shares') ? 'NEW answer' : 'OLD answer';
  };
  const tasks = [{ prompt: 'Summarize: Ann ships.', expected_output: '', expectations: ['Names Ann'] }];
  const result = await runSkillEvals({ skill: FIXED, baseline: { skill: SKILL }, tasks, llm });
  assert.equal(result.against, 'previous');
  assert.deepEqual(result.summary, { withSkill: { passed: 1, total: 1 }, withoutSkill: { passed: 0, total: 1 } });
  assert.equal(prompts.filter((p) => p.includes('<skill>')).length, 2, 'both sides have a skill loaded');
  const plain = await runSkillEvals({ skill: FIXED, tasks, llm });
  assert.equal(plain.against, 'none');
});
