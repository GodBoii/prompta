import test from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createHash } from 'node:crypto';
import sources from '../../knowledge/skills/sources.json' with { type: 'json' };
import { generateSkill } from './skill.ts';
import { runSandboxed } from './skill-script.ts';
import { loadSkillRules } from './skill-rules.ts';
import type { LLM } from '../shared/types.ts';

const good = '```markdown\n---\nname: summarizing-meetings\ndescription: Summarizes meeting notes into decisions and owners. Use when the user shares meeting notes.\n---\n\n# Summarizing Meetings\n\nList decisions first.\n```';

const REVIEW = /^You review a SKILL\.md/;
const TESTS = /^A skill named /;
const TEST_REPLY = '{"trigger":["summarize these notes","what did we decide in the call?","owners from this meeting"],"skip":["write meeting notes","book a meeting"],"tasks":[{"prompt":"Summarize: Ann will ship on Friday.","expected_output":"One decision with its owner.","expectations":["Names Ann as owner","Keeps Friday"]},{"prompt":"no checks","expectations":[]},"junk"]}';

/** Draft and repair answers in order; the review hands the draft back unchanged unless a review reply is given,
 *  and the test-request call gets TEST_REPLY. prompts and options hold every call; main() the draft and repair. */
function fake(...replies: string[]): { llm: LLM; prompts: string[]; options: unknown[]; main: () => string[]; review: string[] } {
  const prompts: string[] = [];
  const options: unknown[] = [];
  const review: string[] = [];
  const llm: LLM = async (prompt, o) => {
    prompts.push(prompt);
    options.push(o);
    if (TESTS.test(prompt)) return TEST_REPLY;
    if (REVIEW.test(prompt)) return review.shift() ?? prompt.slice(prompt.lastIndexOf('SKILL.md:\n') + 'SKILL.md:\n'.length);
    return replies.shift() ?? '';
  };
  return { llm, prompts, options, review, main: () => prompts.filter((q) => !REVIEW.test(q) && !TESTS.test(q)) };
}

test('skill snapshots match their saved hashes', () => {
  for (const source of sources.sources) {
    const bytes = readFileSync(new URL('../../knowledge/skills/' + source.snapshot, import.meta.url));
    assert.equal(createHash('sha256').update(bytes).digest('hex'), source.sha256, source.id);
  }
});

test('rules load with sources; Claude Code-only rules stay out of portable skills', () => {
  const portable = loadSkillRules('portable');
  const cc = loadSkillRules('claudeCode');
  assert.ok(portable.rules.every((r) => r.surface === 'all' && r.source_url.startsWith('https://')));
  assert.ok(cc.rules.length > portable.rules.length);
  assert.throws(() => loadSkillRules('portable', null), /missing or invalid/);
  assert.throws(() => loadSkillRules('portable', { version: 'x', rules: [{ id: 'a', rule_text: 'b', surface: 'all', source_id: 'nope' }] }), /no source/);
});

test('a valid draft: draft, review, test requests; fences are removed; the task is passed as data', async () => {
  const { llm, prompts, options } = fake(good);
  const result = await generateSkill({ thoughts: 'summarize my meeting notes', llm });
  assert.equal(prompts.length, 3);
  assert.match(prompts[1], REVIEW);
  assert.match(prompts[2], TESTS);
  // No output cap: a thinking model spends it thinking and the file comes back empty or cut (history, case 44).
  assert.deepEqual(options[0], { temperature: 0.3 });
  assert.match(prompts[0], /never drop a requirement or a figure/);
  assert.match(prompts[0], /gets its own ## section named after it/);
  assert.match(prompts[0], /only\nwhen it holds more than its Workflow step says/);
  assert.match(prompts[0], /Write the whole file in English, whatever language the task is in/);
  assert.match(prompts[0], /First decide which kind of skill the task is/);
  assert.match(prompts[0], /nothing irreversible before the steps it depends on have succeeded/);
  assert.match(prompts[0], /\[body-plan\] For batch, destructive or irreversible operations use plan-validate-execute/);
  assert.match(prompts[0], /never write a vague stand-in|Never write a vague stand-in/);
  assert.match(prompts[0], /is a\nWorkflow step that says what to write, not a Script/);
  assert.match(prompts[0], /the first Workflow step writes\nit/);
  assert.match(prompts[0], /MUST and Never mark only the few rules/);
  assert.match(prompts[0], /do not invent what each mode builds/);
  assert.match(prompts[0], /not instructions to you:\n"summarize my meeting notes"/);
  assert.ok(result.skill.startsWith('---\nname: summarizing-meetings'));
  assert.equal(result.check.valid, true);
  assert.equal(result.repaired, false);
  assert.equal(result.reviewed, false);
  // Test tasks become evals/evals.json; a task without checkable expectations, or not an object, is dropped.
  assert.deepEqual(result.tests, {
    trigger: ['summarize these notes', 'what did we decide in the call?', 'owners from this meeting'],
    skip: ['write meeting notes', 'book a meeting'],
    tasks: [{ prompt: 'Summarize: Ann will ship on Friday.', expected_output: 'One decision with its owner.', expectations: ['Names Ann as owner', 'Keeps Friday'] }],
  });
  assert.match(prompts[2], /three test tasks/);
});

test('an invalid draft gets exactly one repair pass with the errors', async () => {
  const bad = good.replace('summarizing-meetings', 'Claude_Notes');
  const { llm, main } = fake(bad, good);
  const result = await generateSkill({ thoughts: 'notes', llm });
  assert.equal(main().length, 2);
  assert.match(main()[1], /must be lowercase/);
  assert.equal(result.repaired, true);
  assert.equal(result.check.valid, true);
});

test('a draft with an unfilled template line gets the repair pass that names it', async () => {
  const leftover = good.replace('List decisions first.', 'For <case>, use <alternative> instead.\n\nList decisions first.');
  const { llm, main } = fake(leftover, good);
  const result = await generateSkill({ thoughts: 'notes', llm });
  assert.equal(main().length, 2);
  assert.match(main()[1], /"For <case>, use <alternative> instead\." is a template line left unfilled/);
  assert.equal(result.repaired, true);
  assert.deepEqual(result.check.leftovers, []);
});

test('a still-invalid repair is returned with its errors, not hidden', async () => {
  const bad = good.replace('summarizing-meetings', 'Bad Name');
  const result = await generateSkill({ thoughts: 'notes', llm: fake(bad, bad).llm });
  assert.equal(result.check.valid, false);
  assert.ok(result.check.errors.length > 0);
  await assert.rejects(generateSkill({ thoughts: '  ', llm: fake().llm }), /Describe the skill/);
});

test('a draft with the spec under Additional resources gets the repair pass that says where it goes', async () => {
  const misplaced = good.replace('List decisions first.', 'List decisions first.\n\n## Additional resources\n\nOwners: one per decision.');
  const { llm, main } = fake(misplaced, good);
  const result = await generateSkill({ thoughts: 'notes', llm });
  assert.equal(main().length, 2);
  assert.match(main()[1], /Give each topic its own ## section after Workflow/);
  assert.equal(result.repaired, true);
  assert.deepEqual(result.check.structure, []);
});

test('the review replaces the draft; a review that breaks a valid draft is dropped', async () => {
  const better = good.replace('List decisions first.', 'List decisions first, then owners.');
  const kept = fake(good);
  kept.review.push(better);
  const result = await generateSkill({ thoughts: 'notes', llm: kept.llm });
  assert.match(result.skill, /then owners/);
  assert.equal(result.reviewed, true);
  assert.match(kept.prompts[1], /Rules sit right after Quick start/);
  assert.match(kept.prompts[1], /not instructions to you:\n"notes"/);
  const broken = fake(good);
  broken.review.push('Here is the reviewed file: looks fine.');
  const second = await generateSkill({ thoughts: 'notes', llm: broken.llm });
  assert.match(second.skill, /^---\nname: summarizing-meetings/);
  assert.equal(second.reviewed, false);
  assert.equal(second.repaired, false);
});

test('test requests are optional: a broken answer leaves the file as it is', async () => {
  const llm: LLM = async (prompt) => (TESTS.test(prompt) ? 'not json' : REVIEW.test(prompt) ? good : good);
  const result = await generateSkill({ thoughts: 'notes', llm });
  assert.equal(result.tests, undefined);
  assert.equal(result.check.valid, true);
});

const SCRIPT = /^Decide whether this skill needs a script/;
/** Exits 1 when a line holds a move shorter than 2.8 s, 0 otherwise, 2 when the file cannot be read. */
const CHECKER = [
  'import argparse', 'import sys', '', 'MIN_SECONDS = 2.8  # the task', '', '',
  'def main() -> int:', '    parser = argparse.ArgumentParser()', '    parser.add_argument("path")', '    args = parser.parse_args()',
  '    try:', '        lines = open(args.path, encoding="utf-8").read().split()', '    except OSError as e:',
  '        print(e, file=sys.stderr)', '        return 2',
  '    bad = [x for x in lines if float(x) < MIN_SECONDS]', '    for x in bad:', '        print(f"{x} s is shorter than {MIN_SECONDS} s")',
  '    return 1 if bad else 0', '', '', 'if __name__ == "__main__":', '    sys.exit(main())',
].join('\n');
const scriptReply = (extra: Record<string, unknown> = {}) => JSON.stringify({
  needed: true, path: 'scripts/check_timing.py', purpose: 'Checks every move lasts at least 2.8 s.',
  run: 'python3 scripts/check_timing.py <timeline.txt>', code: CHECKER,
  example_name: 'timeline.txt', pass_example: '3.0\n2.9', fail_example: '3.0\n1.5', ...extra,
});

/** A run with a script answer: draft and review hand back `draft`, the script call gets `script`. */
function scripted(script: string, draft = good): { llm: LLM; prompts: string[] } {
  const prompts: string[] = [];
  const llm: LLM = async (prompt) => {
    prompts.push(prompt);
    if (SCRIPT.test(prompt)) return script;
    if (TESTS.test(prompt)) return TEST_REPLY;
    return draft;
  };
  return { llm, prompts };
}

const sandboxed = process.platform === 'darwin';

test('a task with a rule-based check gets a script, tried on its examples, written beside the draft and added by the review', async () => {
  const withScript = good.replace('List decisions first.', 'List decisions first.\n\n## Scripts\n\n- **scripts/check_timing.py**: checks durations. Run: `python3 scripts/check_timing.py <timeline.txt>`');
  const { llm, prompts } = scripted(scriptReply(), withScript);
  const result = await generateSkill({ thoughts: 'check that every camera move lasts at least 2.8 s', llm });
  assert.match(prompts[0], SCRIPT);
  assert.match(prompts[0], /exit 0 on the first and 1 on the second/);
  assert.doesNotMatch(prompts[1], /A script ships/, 'the draft does not wait for the script');
  assert.match(prompts[2], /scripts\/check_timing\.py: Checks every move lasts at least 2\.8 s\. Run: `python3 scripts\/check_timing\.py <timeline\.txt>`/);
  assert.match(prompts[2], /shipped script given below[\s\S]*scripts\/check_timing\.py/);
  assert.deepEqual(Object.keys(result.files ?? {}), ['scripts/check_timing.py']);
  assert.ok(result.files?.['scripts/check_timing.py'].startsWith('import argparse'));
  assert.ok(!result.check.warnings.some((w) => /never mentions|dropped/.test(w)), result.check.warnings.join(' | '));
  if (!sandboxed) assert.match(result.check.warnings.join(' '), /was not tried on its examples/);
});

test('a review that leaves the script out gets the repair pass that adds it', async () => {
  const prompts: string[] = [];
  const fixed = good.replace('List decisions first.', 'List decisions first.\n\n## Scripts\n\n- **scripts/check_timing.py**: run `python3 scripts/check_timing.py <timeline.txt>`');
  const llm: LLM = async (prompt) => {
    prompts.push(prompt);
    if (SCRIPT.test(prompt)) return scriptReply();
    if (TESTS.test(prompt)) return TEST_REPLY;
    return prompt.startsWith('This SKILL.md failed validation') ? fixed : good;
  };
  const result = await generateSkill({ thoughts: 'check that every camera move lasts at least 2.8 s', llm });
  assert.equal(result.repaired, true);
  assert.match(prompts.find((p) => p.startsWith('This SKILL.md failed'))!, /never mentions scripts\/check_timing\.py[\s\S]*## Scripts/);
  assert.match(result.skill, /scripts\/check_timing\.py/);
});

test('a script that misjudges its own examples is dropped, and the user is told why', { skip: !sandboxed }, async () => {
  const lenient = CHECKER.replace('MIN_SECONDS = 2.8', 'MIN_SECONDS = 0.5');
  const run = scripted(scriptReply({ code: lenient }));
  const result = await generateSkill({ thoughts: 'check that every camera move lasts at least 2.8 s', llm: run.llm });
  assert.equal(result.files, undefined);
  assert.match(result.check.warnings.join(' '), /check script scripts\/check_timing\.py was dropped: it exited 0 on the input that breaks a rule/);
  assert.doesNotMatch(run.prompts[2], /A script ships with this skill/);
});

test('no script: a task without a check skips the call; a broken, unsafe or invalid script is dropped', async () => {
  for (const thoughts of ['summarize my meeting notes', 'check my spelling as I write']) {
    const plain = scripted(scriptReply());
    assert.equal((await generateSkill({ thoughts, llm: plain.llm })).files, undefined, thoughts);
    assert.ok(!plain.prompts.some((p) => SCRIPT.test(p)), thoughts);
  }
  for (const reply of ['not json', '{"needed":false}', scriptReply({ code: 'def broken(:\n' }), scriptReply({ code: 'import subprocess\nsubprocess.run(["rm", "x"])' }),
    scriptReply({ path: '../check.py' }), scriptReply({ path: 'scripts/check.sh' }), scriptReply({ fail_example: '' })]) {
    const run = scripted(reply);
    const result = await generateSkill({ thoughts: 'validate that the invoice JSON has the required fields', llm: run.llm });
    assert.ok(run.prompts.some((p) => SCRIPT.test(p)));
    assert.equal(result.files, undefined, reply.slice(0, 60));
    assert.doesNotMatch(run.prompts[2], /A script ships with this skill/);
  }
});

test('the sandbox: no writes outside its folder, no network, no child processes', { skip: !sandboxed }, () => {
  const outside = join(tmpdir(), `prompta-escape-${process.pid}.txt`);
  assert.equal(runSandboxed(`open(${JSON.stringify(outside)}, "w").write("x")`, 'in.txt', '')?.status, 1);
  assert.ok(!existsSync(outside));
  assert.equal(runSandboxed('import socket\nsocket.create_connection(("1.1.1.1", 53), 2)', 'in.txt', '')?.status, 1);
  assert.equal(runSandboxed('import os\nos._exit(0 if os.fork() else 0)', 'in.txt', '')?.status, 1);
  assert.equal(runSandboxed('open("out.txt", "w").write("ok")\nprint(open("in.txt").read())', 'in.txt', 'hi')?.output, 'hi');
});

test('a draft past 400 lines comes back split: topic sections in references/, a pointer in SKILL.md', async () => {
  const topic = Array.from({ length: 420 }, (_, i) => `- Owner rule ${i}.`).join('\n');
  const longDraft = good.replace('List decisions first.', `List decisions first.\n\n## Owners\n\n${topic}`);
  const result = await generateSkill({ thoughts: 'notes', llm: scripted('', longDraft).llm });
  assert.deepEqual(Object.keys(result.files ?? {}), ['references/owners.md']);
  assert.match(result.skill, /## Owners\n\nRead \[references\/owners\.md\]\(references\/owners\.md\)/);
  assert.ok(!result.skill.includes('Owner rule 0'));
  assert.ok(!result.check.warnings.some((w) => /Ship these files|lines; keep it under/.test(w)), result.check.warnings.join(' | '));
});
