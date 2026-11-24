import test from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

/** E2E process boundary: Python/UI calls the bridge exactly like this — JSON on stdin, JSON on stdout. */

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const bridge = join(root, 'desktop', 'bridge.ts');

function call(payload: unknown): { ok: boolean; data: Record<string, unknown>; stderr: string } {
  const result = spawnSync(process.execPath, [bridge], {
    input: JSON.stringify(payload),
    encoding: 'utf8',
    timeout: 60_000,
    cwd: root,
  });
  return {
    ok: result.status === 0,
    data: JSON.parse(result.stdout || '{}') as Record<string, unknown>,
    stderr: result.stderr ?? '',
  };
}

test('bridge: Enter your thoughts returns an error instead of crashing', () => {
  const { data } = call({ thoughts: '   ', model: 'dummy' });
  assert.equal(data.ok, false);
  assert.match(String(data.error), /Enter your thoughts/);
});

test('bridge: without a model it asks to specify one', () => {
  const { data } = call({ thoughts: 'сделай что-нибудь' });
  assert.equal(data.ok, false);
  assert.match(String(data.error), /model/);
});

test('bridge: technique list contains both ready and procedure ones', () => {
  const { data } = call({ thoughts: 'x', model: 'dummy', listTechniques: true });
  const techniques = data.techniques as { key: string; status: string; sources: { title: string; url: string; reference: string }[] }[];
  assert.ok(Array.isArray(techniques));
  assert.ok(techniques.length >= 80, `few techniques: ${techniques.length}`);
  for (const technique of techniques) {
    assert.ok(technique.sources.length > 0, technique.key);
    for (const source of technique.sources) {
      const url = new URL(source.url);
      assert.equal(url.protocol, 'https:');
      assert.ok(['archive.org', 'arxiv.org'].includes(url.hostname));
      assert.ok(source.title && source.reference);
    }
  }
  assert.ok(techniques.some((t) => t.status === 'ready'));
  assert.ok(techniques.some((t) => t.status === 'procedure'));
});

test('bridge: procedure returns steps, not a prompt', () => {
  const { data } = call({
    thoughts: 'отбери похожие примеры',
    provider: 'ollama',
    model: 'dummy',
    manualTechnique: 'icl_knn_selection',
  });
  const procedure = data.procedure as { steps: string[] };
  assert.equal(data.ok, true);
  assert.ok(Array.isArray(procedure.steps));
  assert.ok(procedure.steps.length >= 3);
  assert.equal(data.manual, undefined);
  assert.match(String((data.procedure as { zeroShotPrompt: string }).zeroShotPrompt), /отбери похожие примеры/);
});

test('bridge: every answer says how each attached file reached the model', () => {
  const small = [{ path: 'README.md', content: '# Shop' }, { path: 'src/app.py', content: 'def main(): pass' }];
  const fit = call({ thoughts: 'отбери похожие примеры', provider: 'ollama', model: 'dummy', manualTechnique: 'icl_knn_selection', files: small });
  assert.equal(fit.data.ok, true, JSON.stringify(fit.data));
  assert.deepEqual(fit.data.filesUsed, { 'README.md': 'whole', 'src/app.py': 'whole' });
  const big = (i: number) => ({ path: `notes/n${i}.txt`, content: `note ${i} ${'x'.repeat(20_000)}` });
  const many = call({ thoughts: 'отбери похожие примеры', provider: 'ollama', model: 'dummy', manualTechnique: 'icl_knn_selection', files: [small[0], ...Array.from({ length: 40 }, (_, i) => big(i))] });
  const used = many.data.filesUsed as Record<string, string>;
  assert.equal(used['README.md'], 'whole');
  assert.equal(used['notes/n0.txt'], 'outline', 'its start');
  assert.ok(Object.values(used).includes('tree'), 'forty long files do not all fit');
  assert.equal(call({ thoughts: 'отбери похожие примеры', provider: 'ollama', model: 'dummy', manualTechnique: 'icl_knn_selection' }).data.filesUsed, undefined);
});

test('bridge: manual technique does not ignore the LLM-synthesis ban', () => {
  const { data } = call({ thoughts: 'синтетический тест', model: 'dummy', manualTechnique: 'zero_shot', deterministic: true });
  assert.equal(data.ok, false);
  assert.match(String(data.error), /Disable Skip/);
});

test('bridge: Claude-only mode rejects manual and deterministic bypasses', () => {
  for (const extra of [{ manualTechnique: 'zero_shot' }, { deterministic: true }]) {
    const { data } = call({ thoughts: 'Synthetic parity test', model: 'dummy', target: 'claude', ...extra });
    assert.equal(data.ok, false);
    assert.match(String(data.error), /Claude mode/);
  }
});

test('bridge: all official modes reject unknown targets, wrong types, and manual bypasses', () => {
  for (const extra of [
    { target: 'claude,chatgpt' }, { target: 'open:' }, { target: 'llama' },
    { target: true }, { target: 1 },
    { target: 'chatgpt', manualTechnique: 'zero_shot' }, { target: 'gemini', manualTechnique: 'zero_shot' },
    { target: 'chatgpt', deterministic: true }, { target: 'gemini', deterministic: true },
    { target: 'grok', manualTechnique: 'zero_shot' }, { target: 'grok', deterministic: true },
    { target: 'open:gemma-4-31b', deterministic: true },
  ]) {
    const { data } = call({ thoughts: 'Synthetic parity test', model: 'dummy', ...extra });
    assert.equal(data.ok, false);
    assert.match(String(data.error), /Unknown target|must be a string|cannot use a generic technique|cannot use a generic manual technique/);
  }
});


test('bridge: live progress stays on stderr and preserves the final JSON protocol', () => {
  const { data, stderr } = call({ thoughts: 'Select nearby examples', model: 'dummy',
    manualTechnique: 'icl_knn_selection', reportProgress: true });
  assert.equal(data.ok, true);
  assert.match(stderr, /PROMPTA_PROGRESS /);
  const update = JSON.parse(stderr.split('\n').find((line) => line.startsWith('PROMPTA_PROGRESS '))!.slice('PROMPTA_PROGRESS '.length));
  assert.equal(update.percent, 10);
  assert.equal(update.stage, 'Reading your request…');
});

test('bridge: several techniques — input validation before the model call', () => {
  const cases: [Record<string, unknown>, RegExp][] = [
    [{ manualTechniques: ['zero_shot'] }, /2–100 distinct/],
    [{ manualTechniques: ['zero_shot', 'zero_shot'] }, /2–100 distinct/],
    [{ manualTechniques: ['zero_shot', 42] }, /2–100 distinct/],
    [{ manualTechniques: ['zero_shot', 'few_shot'], manualTechnique: 'zero_shot' }, /2–100 distinct/],
    [{ manualTechniques: ['zero_shot', 'no_such_technique'] }, /Unknown technique/],
    [{ manualTechniques: ['zero_shot', 'icl_knn_selection'] }, /procedure and cannot be combined/],
    [{ manualTechniques: ['zero_shot', 'few_shot'], deterministic: true }, /requires LLM synthesis/],
    [{ manualTechniques: ['zero_shot', 'few_shot'], target: 'claude' }, /cannot use generic manual techniques/],
  ];
  for (const [extra, error] of cases) {
    const { data } = call({ thoughts: 'синтетический тест', model: 'dummy', ...extra });
    assert.equal(data.ok, false, JSON.stringify(extra));
    assert.match(String(data.error), error, JSON.stringify(extra));
  }
});

test('bridge: "Select all" — more than 10 techniques pass validation, more than 100 do not', () => {
  const many = Array.from({ length: 101 }, (_, i) => `t${i}`);
  assert.match(String(call({ thoughts: 'x', model: 'dummy', manualTechniques: many }).data.error), /2–100 distinct/);
  const twelve = ['zero_shot', 'few_shot', 'system_prompting', 'role_prompting', 'contextual_prompting', 'prompt_chaining',
    'step_back_prompting', 'chain_of_thought', 'self_consistency', 'tree_of_thoughts', 'react', 'no_such'];
  assert.match(String(call({ thoughts: 'x', model: 'dummy', manualTechniques: twelve }).data.error), /Unknown technique: no_such/);
});

test('bridge: skill requests reject unknown surfaces and prompt targets before calling a model', () => {
  for (const payload of [
    { thoughts: 'x', model: 'dummy', skill: 'web' },
    { thoughts: 'x', model: 'dummy', skill: 'portable', target: 'claude' },
    { thoughts: 'x', model: 'dummy', skill: 'portable', manualTechnique: 'few_shot' },
  ]) {
    const { data } = call(payload);
    assert.equal(data.ok, false);
    assert.match(String(data.error), /skill/i);
  }
});

test('bridge: instruction requests reject unknown targets, prompt targets and skills before calling a model', () => {
  for (const payload of [
    { thoughts: 'x', model: 'dummy', instructions: 'vim' },
    { thoughts: 'x', model: 'dummy', instructions: 'agentsMd', target: 'chatgpt' },
    { thoughts: 'x', model: 'dummy', instructions: 'cursor', manualTechnique: 'few_shot' },
    { thoughts: 'x', model: 'dummy', instructions: 'claudeMd', skill: 'portable' },
  ]) {
    const { data } = call(payload);
    assert.equal(data.ok, false);
    assert.match(String(data.error), /instructions/i);
  }
});

test('bridge: agent requests reject unknown targets, prompt targets and other file modes before calling a model', () => {
  for (const payload of [
    { thoughts: 'x', model: 'dummy', agent: 'vim' },
    { thoughts: 'x', model: 'dummy', agent: 'codex', target: 'claude' },
    { thoughts: 'x', model: 'dummy', agent: 'cursor', manualTechnique: 'few_shot' },
    { thoughts: 'x', model: 'dummy', agent: 'claudeCode', instructions: 'agentsMd' },
  ]) {
    const { data } = call(payload);
    assert.equal(data.ok, false);
    assert.match(String(data.error), /agent/i);
  }
});

test('bridge: project files without text or in invalid shape are rejected', () => {
  for (const files of ['README.md', [{ path: 'a.md' }], [{ path: '', content: 'x' }], Array.from({ length: 201 }, (_, i) => ({ path: `${i}.md`, content: 'x' })), Array.from({ length: 6 }, (_, i) => ({ path: `${i}.md`, content: 'x'.repeat(900_000) }))]) {
    const { data } = call({ thoughts: 'опиши проект', model: 'dummy', instructions: 'agentsMd', files });
    assert.equal(data.ok, false);
    assert.match(String(data.error), /files|file needs|MB of text/);
  }
});

test('bridge: file modes ask what is open first; Rebuild with the edited answers makes no clarify call', async () => {
  const { createServer } = await import('node:http');
  const { spawn } = await import('node:child_process');
  const prompts: string[] = [];
  const server = createServer((req, res) => {
    let body = '';
    req.on('data', (chunk) => { body += chunk; });
    req.on('end', () => {
      const prompt = String(JSON.parse(body).prompt);
      prompts.push(prompt);
      const answer = prompt.includes('First list what the request leaves open')
        ? JSON.stringify({ questions: [{ question: 'Which language?', default: 'English' }], assumptions: ['no badges'] })
        : prompt.startsWith('A skill named ')
        ? JSON.stringify({ trigger: ['write a README for this repo'], skip: ['fix the CI badge'] })
        : '---\nname: writing-readmes\ndescription: Writes READMEs. Use when the user asks for a README.\n---\n\n# Writing READMEs\n\nWrite it.\n';
      res.end(JSON.stringify({ response: answer }));
    });
  });
  await new Promise<void>((resolve) => server.listen(0, '127.0.0.1', resolve));
  const { port } = server.address() as { port: number };
  const run = (payload: unknown) => new Promise<Record<string, any>>((resolve) => {
    const child = spawn(process.execPath, [bridge], { cwd: root });
    let out = '';
    child.stdout.on('data', (chunk) => { out += chunk; });
    child.on('close', () => resolve(JSON.parse(out || '{}')));
    child.stdin.end(JSON.stringify(payload));
  });
  try {
    const base = { thoughts: 'a README skill', provider: 'ollama', model: 'synthetic', baseUrl: `http://127.0.0.1:${port}`, skill: 'portable' };
    const first = await run(base);
    assert.equal(first.ok, true, JSON.stringify(first));
    // The skill's own review and test-request calls come after the file; they are not what this test counts.
    const own = () => prompts.filter((p) => !/^You review a SKILL\.md|^A skill named /.test(p));
    assert.equal(own().length, 2, 'one clarify call, then the file');
    assert.equal(prompts.length, 4, 'then its review and test requests');
    assert.deepEqual(first.skill.clarify, { questions: [{ question: 'Which language?', default: 'English' }], assumptions: ['no badges'] });
    assert.match(prompts[1], /"answer":"English"/);
    assert.deepEqual(first.skill.tests, { trigger: ['write a README for this repo'], skip: ['fix the CI badge'] }, 'the window gets the test requests');
    assert.equal(first.skill.reviewed, false, 'a review that hands the file back unchanged is not a change');
    prompts.length = 0;
    const edited = { questions: [{ question: 'Which language?', default: 'Russian' }], assumptions: [] };
    const rebuilt = await run({ ...base, clarify: edited });
    assert.equal(rebuilt.ok, true, JSON.stringify(rebuilt));
    assert.equal(own().length, 1, 'Rebuild writes the file only');
    assert.match(own()[0], /"answer":"Russian"/);
    assert.deepEqual(rebuilt.skill.clarify, edited);
  } finally {
    server.close();
  }
});

test('bridge: skillReview checks an existing skill and keeps only files inside its folder', async () => {
  const { createServer } = await import('node:http');
  const { spawn } = await import('node:child_process');
  const prompts: string[] = [];
  const server = createServer((req, res) => {
    let body = '';
    req.on('data', (chunk) => { body += chunk; });
    req.on('end', () => {
      const prompt = String(JSON.parse(body).prompt);
      prompts.push(prompt);
      const ids = [...prompt.matchAll(/^\d+\. \[([^\]]+)\]/gm)].map((m) => m[1]);
      const results = ids.map((id) => ({ id, status: id === 'check:lean' ? 'fail' : 'pass', quote: '', reason: 'seen', fix: 'Cut it.' }));
      res.end(JSON.stringify({ response: JSON.stringify({ results }) }));
    });
  });
  await new Promise<void>((resolve) => server.listen(0, '127.0.0.1', resolve));
  const { port } = server.address() as { port: number };
  const run = (payload: unknown) => new Promise<Record<string, any>>((resolve) => {
    const child = spawn(process.execPath, [bridge], { cwd: root });
    let out = '';
    child.stdout.on('data', (chunk) => { out += chunk; });
    child.on('close', () => resolve(JSON.parse(out || '{}')));
    child.stdin.end(JSON.stringify(payload));
  });
  const base = { thoughts: 'check', provider: 'ollama', model: 'synthetic', baseUrl: `http://127.0.0.1:${port}` };
  try {
    const skillReview = {
      skill: '---\nname: grading-runs\ndescription: Grades eval runs. Use when runs finish.\n---\n\nRead `agents/grader.md`.\n',
      files: { 'agents/grader.md': '# Grader', '../etc/passwd': 'no', '.git/config': 'no', 'SKILL.md': 'dup' },
      intent: 'grade runs',
    };
    const result = await run({ ...base, skillReview });
    assert.equal(result.ok, true, JSON.stringify(result));
    assert.deepEqual(Object.keys(result.skillReview.files), ['agents/grader.md']);
    assert.equal(result.skillReview.verdict, 'accept', 'a failed advice item does not send it back');
    assert.equal(result.skillReview.findings.find((f: any) => f.id === 'check:lean').status, 'fail');
    assert.equal(result.skillReview.intent, 'grade runs');
    assert.equal(prompts.length, 1);
    assert.ok(!prompts[0].includes('etc/passwd') && !prompts[0].includes('.git/config'));
    const bad = await run({ ...base, skillReview: { skill: 'x', surface: 'everywhere' } });
    assert.equal(bad.ok, false);
    assert.match(String(bad.error), /surface/);
  } finally {
    server.close();
  }
});

test('bridge: skillEvals runs each test task with and without the skill and returns the graded runs', async () => {
  const { createServer } = await import('node:http');
  const { spawn } = await import('node:child_process');
  const prompts: string[] = [];
  const server = createServer((req, res) => {
    let body = '';
    req.on('data', (chunk) => { body += chunk; });
    req.on('end', () => {
      const prompt = String(JSON.parse(body).prompt);
      prompts.push(prompt);
      const answer = prompt.startsWith('Grade an answer')
        ? JSON.stringify({ results: [{ passed: prompt.includes('decision: Ann'), evidence: 'x' }] })
        : prompt.includes('<skill>') ? 'decision: Ann' : 'some notes';
      res.end(JSON.stringify({ response: answer }));
    });
  });
  await new Promise<void>((resolve) => server.listen(0, '127.0.0.1', resolve));
  const { port } = server.address() as { port: number };
  const run = (payload: unknown) => new Promise<Record<string, any>>((resolve) => {
    const child = spawn(process.execPath, [bridge], { cwd: root });
    let out = '';
    child.stdout.on('data', (chunk) => { out += chunk; });
    child.on('close', () => resolve(JSON.parse(out || '{}')));
    child.stdin.end(JSON.stringify(payload));
  });
  try {
    const skillEvals = {
      skill: '---\nname: x\ndescription: Does x. Use when asked.\n---\n\nList decisions.\n',
      files: { 'references/a.md': '# A', 'agents/deep/b.md': '# B', '../etc/passwd': 'no' },
      tasks: [{ prompt: 'Summarize: Ann decides.', expected_output: '', expectations: ['Names Ann'] }, { prompt: 'no checks', expectations: [] }],
    };
    const result = await run({ thoughts: 'x', provider: 'ollama', model: 'synthetic', baseUrl: `http://127.0.0.1:${port}`, skillEvals });
    assert.equal(result.ok, true, JSON.stringify(result));
    assert.deepEqual(result.skillEvals.summary, { withSkill: { passed: 1, total: 1 }, withoutSkill: { passed: 0, total: 1 } });
    assert.equal(prompts.length, 4, 'one task: two answers, two grades');
    assert.ok(!prompts.some((p) => p.includes('etc/passwd')), 'a file outside the skill folder is dropped');
    assert.ok(prompts.some((p) => p.includes('<file path="agents/deep/b.md">')), 'a nested file of the folder is kept');
    assert.ok(result.skillEvals.usage.calls >= 4);
    const empty = await run({ thoughts: 'x', provider: 'ollama', model: 'synthetic', baseUrl: `http://127.0.0.1:${port}`, skillEvals: { skill: 'x', tasks: [] } });
    assert.equal(empty.ok, false);
    assert.match(String(empty.error), /no test tasks/);
  } finally {
    server.close();
  }
});

test('bridge: skillTests writes test tasks for an existing skill from its SKILL.md', async () => {
  const { createServer } = await import('node:http');
  const { spawn } = await import('node:child_process');
  const prompts: string[] = [];
  const server = createServer((req, res) => {
    let body = '';
    req.on('data', (chunk) => { body += chunk; });
    req.on('end', () => {
      prompts.push(String(JSON.parse(body).prompt));
      const tests = { trigger: ['sum up'], skip: ['calendar'], tasks: [{ prompt: 'Summarize: Ann decides.', expected_output: '', expectations: ['Names Ann'] }] };
      res.end(JSON.stringify({ response: JSON.stringify(tests) }));
    });
  });
  await new Promise<void>((resolve) => server.listen(0, '127.0.0.1', resolve));
  const { port } = server.address() as { port: number };
  const run = (payload: unknown) => new Promise<Record<string, any>>((resolve) => {
    const child = spawn(process.execPath, [bridge], { cwd: root });
    let out = '';
    child.stdout.on('data', (chunk) => { out += chunk; });
    child.on('close', () => resolve(JSON.parse(out || '{}')));
    child.stdin.end(JSON.stringify(payload));
  });
  const base = { thoughts: 'x', provider: 'ollama', model: 'synthetic', baseUrl: `http://127.0.0.1:${port}` };
  try {
    const skill = '---\nname: x\ndescription: Does x. Use when asked.\n---\n\nList decisions.\n';
    const result = await run({ ...base, skillTests: { skill, intent: 'decisions' } });
    assert.equal(result.ok, true, JSON.stringify(result));
    assert.equal(result.skillTests.tasks[0].prompt, 'Summarize: Ann decides.');
    assert.ok(result.skillTests.usage.calls >= 1);
    assert.equal(prompts.length, 1);
    assert.match(prompts[0], /<skill>\n---\nname: x/);
    const bad = await run({ ...base, skillTests: { intent: 'no skill' } });
    assert.equal(bad.ok, false);
    assert.match(String(bad.error), /SKILL\.md text/);
  } finally {
    server.close();
  }
});

test('bridge: skillFix returns the fixed SKILL.md; skillEvals with a baseline runs new against old', async () => {
  const { createServer } = await import('node:http');
  const { spawn } = await import('node:child_process');
  const prompts: string[] = [];
  const fixed = '---\nname: x\ndescription: Does x. Use when asked about x.\n---\n\nList decisions.\n';
  const server = createServer((req, res) => {
    let body = '';
    req.on('data', (chunk) => { body += chunk; });
    req.on('end', () => {
      const prompt = String(JSON.parse(body).prompt);
      prompts.push(prompt);
      let response = fixed;
      if (prompt.startsWith('Grade')) response = JSON.stringify({ results: [{ passed: prompt.includes('NEW'), evidence: 'seen' }] });
      else if (prompt.includes('Request:')) response = prompt.includes('about x') ? 'NEW' : 'OLD';
      res.end(JSON.stringify({ response }));
    });
  });
  await new Promise<void>((resolve) => server.listen(0, '127.0.0.1', resolve));
  const { port } = server.address() as { port: number };
  const run = (payload: unknown) => new Promise<Record<string, any>>((resolve) => {
    const child = spawn(process.execPath, [bridge], { cwd: root });
    let out = '';
    child.stdout.on('data', (chunk) => { out += chunk; });
    child.on('close', () => resolve(JSON.parse(out || '{}')));
    child.stdin.end(JSON.stringify(payload));
  });
  const base = { thoughts: 'x', provider: 'ollama', model: 'synthetic', baseUrl: `http://127.0.0.1:${port}` };
  const skill = '---\nname: x\ndescription: Does x. Use when asked.\n---\n\nList decisions.\n';
  try {
    const problems = [{ id: 'check:description-specific', text: 'Be specific.', quote: 'Use when asked.', fix: 'Say about what.' }, { text: '' }, 'junk'];
    const result = await run({ ...base, skillFix: { skill, files: { 'references/a.md': '# A', '../x': 'no' }, problems } });
    assert.equal(result.ok, true, JSON.stringify(result));
    assert.equal(result.skillFix.skill, fixed);
    assert.equal(result.skillFix.changed, true);
    assert.equal(result.skillFix.problems.length, 1);
    assert.match(prompts[0], /Change: Say about what\./);
    assert.ok(prompts[0].includes('references/a.md') && !prompts[0].includes('../x'));
    const tasks = [{ prompt: 'Summarize.', expectations: ['Is new'] }];
    const evals = await run({ ...base, skillEvals: { skill: fixed, tasks, baseline: { skill } } });
    assert.equal(evals.ok, true, JSON.stringify(evals));
    assert.equal(evals.skillEvals.against, 'previous');
    assert.deepEqual(evals.skillEvals.summary.withoutSkill, { passed: 0, total: 1 });
    const none = await run({ ...base, skillFix: { skill, problems: [] } });
    assert.equal(none.ok, false);
    assert.match(String(none.error), /nothing to fix/);
  } finally {
    server.close();
  }
});

test('bridge: skillTriggers tries each request against the description and returns both sides', async () => {
  const { createServer } = await import('node:http');
  const { spawn } = await import('node:child_process');
  const prompts: string[] = [];
  const server = createServer((req, res) => {
    let body = '';
    req.on('data', (chunk) => { body += chunk; });
    req.on('end', () => {
      const prompt = String(JSON.parse(body).prompt);
      prompts.push(prompt);
      const message = prompt.split('<message>')[1] ?? '';
      res.end(JSON.stringify({ response: JSON.stringify({ skill: /notes/.test(message) ? 'x-notes' : null, why: 'w' }) }));
    });
  });
  await new Promise<void>((resolve) => server.listen(0, '127.0.0.1', resolve));
  const { port } = server.address() as { port: number };
  const run = (payload: unknown) => new Promise<Record<string, any>>((resolve) => {
    const child = spawn(process.execPath, [bridge], { cwd: root });
    let out = '';
    child.stdout.on('data', (chunk) => { out += chunk; });
    child.on('close', () => resolve(JSON.parse(out || '{}')));
    child.stdin.end(JSON.stringify(payload));
  });
  try {
    const base = { thoughts: 'x', provider: 'ollama', model: 'synthetic', baseUrl: `http://127.0.0.1:${port}` };
    const skill = '---\nname: x-notes\ndescription: Summarizes notes. Use when asked.\n---\n\nList decisions.\n';
    const result = await run({ ...base, skillTriggers: { skill, trigger: ['my notes', 7, ' '], skip: ['schedule a call'] } });
    assert.equal(result.ok, true, JSON.stringify(result));
    assert.deepEqual(result.skillTriggers.summary, { trigger: { passed: 1, total: 1 }, skip: { passed: 1, total: 1 } });
    assert.equal(prompts.length, 6, 'two requests, three runs each; a non-text request is dropped');
    assert.ok(result.skillTriggers.usage.calls >= 6);
    const none = await run({ ...base, skillTriggers: { skill, trigger: [] } });
    assert.equal(none.ok, false);
    assert.match(String(none.error), /no requests/);
  } finally {
    server.close();
  }
});
