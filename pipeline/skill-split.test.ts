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
  assert.match(skill, /## Camera\n\nRead \[references\/camera\.md\]\(references\/camera\.md\) before any step that involves camera: the camera rules \(Keyframes, Limits\) are there/);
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
  // Test files are for testing the skill, not read by the agent: SKILL.md need not name them.
  assert.deepEqual(validateSkill(front + 'Body.\n', 'portable', ['evals/evals.json', 'evals/README.md']).structure, []);
});

test('a second section moves when one is not enough; a file without subheadings gets no contents list', () => {
  const two = long().replace("...", "").replace(/(## Subtitles\n\n)/, '$1' + rules(200, 'Extra').join('\n') + '\n');
  const { files } = splitLongSkill(two);
  assert.deepEqual(Object.keys(files).sort(), ['references/camera.md', 'references/subtitles.md']);
  assert.ok(!files['references/subtitles.md'].includes('## Contents'));
});

test('the pointer names the Workflow step that needs the file, and the step links it', () => {
  const md = long().replace('- Step rule 3: keep value 3.', '- [ ] Step 4: Set the `camera` keyframes for each scene.');
  const { skill } = splitLongSkill(md);
  assert.match(skill, /- \[ \] Step 4: Set the `camera` keyframes for each scene\. Read \[references\/camera\.md\]\(references\/camera\.md\) first\./);
  assert.match(skill, /Read \[references\/camera\.md\]\(references\/camera\.md\) when you reach the step "Set the camera keyframes for each scene\.": the camera rules/);
});

test('a long Workflow with nothing else to move gives up its longest step details', () => {
  const detail = (n: number) => Array.from({ length: n }, (_, i) => `  - detail ${i}: value ${i}.`);
  const md = front + ['## Rules', '', ...rules(5, 'Hard'), '', '## Workflow', '',
    '- [ ] Step 1: Prepare the timeline.', ...detail(250), '- [ ] Step 2: Render.', ...detail(10),
    '- [ ] Step 3: Check the subtitles.', ...detail(180), ''].join('\n');
  const { skill, files } = splitLongSkill(md);
  assert.deepEqual(Object.keys(files), ['references/workflow-prepare-the-timeline.md']);
  assert.match(skill, /- \[ \] Step 1: Prepare the timeline\.\n  Read \[references\/workflow-prepare-the-timeline\.md\]\(references\/workflow-prepare-the-timeline\.md\) for this step/);
  assert.match(files['references/workflow-prepare-the-timeline.md'], /^# Prepare the timeline\.\n\n- detail 0: value 0\.\n/);
  assert.ok(skill.includes('  - detail 179: value 179.'), 'Step 3 stays: the body is short enough once Step 1 moved');
  assert.ok(skill.includes('- Hard rule 4'));
  const check = validateSkill(skill, 'portable', Object.keys(files));
  assert.deepEqual(check.structure, []);
  assert.ok(!check.warnings.some((w) => /lines; keep it under|Ship these/.test(w)), check.warnings.join(' | '));
});

test('a Workflow split by ### subsections moves the long one with its headings promoted', () => {
  const md = front + ['## Workflow', '', '### Record', '', ...rules(300, 'Rec'), '', '#### Audio', '', 'Mono.', '',
    '### Publish', '', ...rules(150, 'Pub'), ''].join('\n');
  const { skill, files } = splitLongSkill(md);
  assert.deepEqual(Object.keys(files), ['references/workflow-record.md']);
  assert.match(files['references/workflow-record.md'], /^# Record\n\n## Contents\n|^# Record\n\n- Rec rule 0/);
  assert.match(files['references/workflow-record.md'], /\n## Audio\n/);
  assert.match(skill, /### Record\n\nRead \[references\/workflow-record\.md\]/);
  assert.ok(skill.includes('- Pub rule 149'));
});

test('a long body with no topic section to move is left for the warning, not cut', () => {
  const flat = front + '## Workflow\n\n' + rules(520, 'Step').join('\n') + '\n';
  assert.deepEqual(splitLongSkill(flat).files, {});
  assert.match(validateSkill(flat, 'portable').warnings.join(' '), /The body is \d+ lines/);
});
