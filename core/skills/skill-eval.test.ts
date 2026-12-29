import test from 'node:test';
import assert from 'node:assert/strict';
import { buildGradePrompt, parseGrades, runSkillEvals } from './skill-eval.ts';
import type { LLM } from '../shared/types.ts';

const SKILL = '---\nname: summarizing-meetings\ndescription: Summarizes meetings. Use when notes are shared.\n---\n\nList decisions first.\n';
const tasks = [
  { prompt: 'Summarize: Ann ships Friday.', expected_output: 'A decision.', expectations: ['Names Ann', 'Keeps Friday'] },
  { prompt: 'Summarize: no decisions.', expected_output: '', expectations: ['Says there are none'] },
];

test('each task runs with and without the skill; a blind grader checks every expectation', async () => {
  const prompts: string[] = [];
  const llm: LLM = async (prompt) => {
    prompts.push(prompt);
    if (prompt.startsWith('Grade an answer')) {
      const withSkill = prompt.includes('WITH-SKILL');
      const count = (prompt.match(/^\d+\. /gm) ?? []).length;
      return JSON.stringify({ results: Array.from({ length: count }, () => ({ passed: withSkill, evidence: 'seen' })) });
    }
    return prompt.includes('<skill>') ? 'WITH-SKILL answer' : 'plain answer';
  };
  const progress: number[] = [];
  const result = await runSkillEvals({ skill: SKILL, files: { 'references/a.md': '# A' }, tasks, llm, onProgress: (d) => progress.push(d) });
  assert.equal(prompts.length, 8);
  assert.deepEqual(result.summary, { withSkill: { passed: 3, total: 3 }, withoutSkill: { passed: 0, total: 3 } });
  assert.equal(result.runs[0].withSkill.output, 'WITH-SKILL answer');
  assert.equal(result.runs[1].withoutSkill.results[0].text, 'Says there are none');
  const withPrompt = prompts.find((p) => p.includes('<skill>'))!;
  assert.match(withPrompt, /<file path="references\/a\.md">\n# A\n<\/file>/);
  assert.match(withPrompt, /Request:\nSummarize: Ann ships Friday\./);
  assert.ok(prompts.includes('Summarize: Ann ships Friday.'), 'without the skill the request goes as it is');
  assert.ok(!prompts.filter((p) => p.startsWith('Grade')).some((p) => /<skill>|SKILL\.md/.test(p)), 'the grader is not told which side it grades');
  assert.deepEqual(progress.at(-1), 8);
});

test('a missing or broken verdict fails the expectation', () => {
  assert.deepEqual(parseGrades('not json', ['a']), [{ text: 'a', passed: false, evidence: 'No verdict from the grader.' }]);
  assert.deepEqual(parseGrades('{"results":[{"passed":"yes"},{"passed":true,"evidence":"ok"}]}', ['a', 'b']).map((r) => r.passed), [false, true]);
  assert.match(buildGradePrompt('r', ['x'], 'out'), /<answer>\nout\n<\/answer>/);
});

test('nothing to run is an error, not an empty report', async () => {
  const llm: LLM = async () => '';
  await assert.rejects(runSkillEvals({ skill: SKILL, tasks: [], llm }), /no test tasks/);
  await assert.rejects(runSkillEvals({ skill: ' ', tasks, llm }), /no SKILL\.md/);
  await assert.rejects(runSkillEvals({ skill: SKILL, tasks, llm: async () => { throw new Error('rate limit'); } }), /rate limit/);
});

test('a call that fails once is asked again; the run keeps the rest', async () => {
  let failed = false;
  const llm: LLM = async (prompt) => {
    if (!failed && !prompt.startsWith('Grade')) {
      failed = true;
      throw new Error('ollama returned an empty response');
    }
    if (prompt.startsWith('Grade')) return JSON.stringify({ results: [{ passed: true, evidence: 'ok' }, { passed: true, evidence: 'ok' }] });
    return 'answer';
  };
  const result = await runSkillEvals({ skill: SKILL, tasks: tasks.slice(0, 1), llm });
  assert.equal(result.summary.withSkill.passed, 2);
  await assert.rejects(runSkillEvals({ skill: SKILL, tasks: tasks.slice(0, 1), llm: async () => { throw new Error('down'); } }), /down/);
});
