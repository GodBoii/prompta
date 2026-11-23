import test from 'node:test';
import assert from 'node:assert/strict';
import { splitLongSkill } from './skill-split.ts';
import { validateSkill } from './skill-validate.ts';

const front = '---\nname: recording-demos\ndescription: Records demo videos. Use when asked for a demo.\n---\n\n# Recording Demos\n\n';
const rules = (n: number, what: string) => Array.from({ length: n }, (_, i) => `- ${what} rule ${i}: keep value ${i}.`);

function long(): string {
  return front + [
    '## Quick start', '', 'Run the recorder.', '',
    '## Rules', '', ...rules(5, 'Hard'), '',
    '## Workflow', '', ...rules(40, 'Step'), '',
    '## Camera', '', ...rules(20, 'Zoom'), '', '### Keyframes', '', ...rules(200, 'Keyframe'), '',
    '```', '## not a heading', '### nor this', '```', '', '### Limits', '', ...rules(20, 'Limit'), '',
    '## Subtitles', '', ...rules(120, 'Caption'), '',
    '## Encoding', '', ...rules(10, 'Codec'), '',
  ].join('\n');
}

test('a short skill comes back as it is', () => {
  const short = front + '## Quick start\n\nRun it.\n';
  assert.deepEqual(splitLongSkill(short), { skill: short, files: {} });
});

test('a long skill: the largest topic sections move to references/, the core and short topics stay', () => {
  const { skill, files } = splitLongSkill(long());
  // Camera alone brings the body under 300 lines, so Subtitles stays.
  assert.deepEqual(Object.keys(files), ['references/camera.md']);
  const body = skill.slice(front.length);
  assert.ok(body.split('\n').length < 300, 'SKILL.md is short again');
  for (const kept of ['## Quick start', '## Rules', '- Hard rule 4', '- Step rule 39', '- Caption rule 119', '## Encoding', '- Codec rule 9']) assert.ok(skill.includes(kept), kept);
  assert.match(skill, /## Camera\n\nRead \[references\/camera\.md\]\(references\/camera\.md\) before any step that involves camera \(Keyframes, Limits\)/);
  // The reference file: title, contents for a long file, headings one level up, code blocks untouched, nothing lost.
  const camera = files['references/camera.md'];
  assert.match(camera, /^# Camera\n\n## Contents\n\n- Keyframes\n- Limits\n\n- Zoom rule 0/);
  assert.match(camera, /\n## Keyframes\n/);
  assert.match(camera, /```\n## not a heading\n### nor this\n```/);
  for (let i = 0; i < 200; i++) assert.ok(camera.includes(`- Keyframe rule ${i}:`));
  assert.equal(skill.match(/Keyframe rule/g), null, 'moved, not copied');
});

test('the split skill passes the checks once its files ship with it', () => {
  const { skill, files } = splitLongSkill(long());
  const check = validateSkill(skill, 'portable', Object.keys(files));
  assert.deepEqual(check.structure, []);
  assert.ok(!check.warnings.some((w) => /Ship these files|never mentions|lines; keep it under/.test(w)), check.warnings.join(' | '));
  assert.match(validateSkill(skill, 'portable').warnings.join(' '), /Ship these files next to SKILL\.md or remove the mentions: references\/camera\.md/);
  assert.match(validateSkill(front + 'Body.\n', 'portable', ['scripts/check.py']).warnings.join(' '), /never mentions scripts\/check\.py/);
});

test('a second section moves when one is not enough; a file without subheadings gets no contents list', () => {
  const two = long().replace("...", "").replace(/(## Subtitles\n\n)/, '$1' + rules(200, 'Extra').join('\n') + '\n');
  const { files } = splitLongSkill(two);
  assert.deepEqual(Object.keys(files).sort(), ['references/camera.md', 'references/subtitles.md']);
  assert.ok(!files['references/subtitles.md'].includes('## Contents'));
});

test('a long body with no topic section to move is left for the warning, not cut', () => {
  const flat = front + '## Workflow\n\n' + rules(520, 'Step').join('\n') + '\n';
  assert.deepEqual(splitLongSkill(flat).files, {});
  assert.match(validateSkill(flat, 'portable').warnings.join(' '), /The body is \d+ lines/);
});
