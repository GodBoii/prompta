import { buildTestsPrompt, parseTests } from './skill.ts';
import type { SkillEvalTask, SkillTests } from './skill.ts';
import { readFrontmatter } from './skill-validate.ts';
import type { LLM } from '../shared/types.ts';
import { PipelineError } from '../shared/types.ts';

/** Test tasks for a skill someone else wrote: the ones its folder already has (evals/evals.json and
 *  evals/trigger-queries.json in skill-creator's format), or, when it has none, written from its own SKILL.md.
 *  Either way they then run with and without the skill (skill-eval.ts). */

export const EVALS_PATH = 'evals/evals.json';
export const QUERIES_PATH = 'evals/trigger-queries.json';
/** An input file a test task names goes into its request up to this size. */
const INPUT_CAP = 20_000;

function parse(text: string | undefined): unknown {
  if (text === undefined) return undefined;
  try {
    return JSON.parse(text);
  } catch {
    return undefined; // a broken file in the folder is the same as none: the review shows the file itself
  }
}

const strings = (value: unknown) =>
  (Array.isArray(value) ? value : []).filter((v): v is string => typeof v === 'string' && v.trim() !== '').map((v) => v.trim());

/** A task's input files, by the paths its "files" lists, inside the request so both sides of the run see them. */
function withInputs(prompt: string, paths: string[], files: Record<string, string>): string {
  if (!paths.length) return prompt;
  const inputs = paths.map((path) => {
    const text = files[path];
    if (text === undefined) return `[Input file not in the skill's folder: ${path}]`;
    const body = text.length > INPUT_CAP ? `${text.slice(0, INPUT_CAP)}\n[… cut: ${text.length - INPUT_CAP} more characters]` : text;
    return `<input path=${JSON.stringify(path)}>\n${body}\n</input>`;
  });
  return `${prompt}\n\nInput files:\n${inputs.join('\n')}`;
}

/** The tests the folder has; undefined when it has none a run can use. A task needs a request and expectations. */
export function readSkillTests(files: Record<string, string>): SkillTests | undefined {
  const evals = parse(files[EVALS_PATH]) as { evals?: unknown } | undefined;
  const tasks = (evals && Array.isArray(evals.evals) ? evals.evals : []).flatMap((e): SkillEvalTask[] => {
    const item = (e ?? {}) as Record<string, unknown>;
    const prompt = typeof item.prompt === 'string' ? item.prompt.trim() : '';
    const expectations = strings(item.expectations);
    if (!prompt || !expectations.length) return [];
    const expected = typeof item.expected_output === 'string' ? item.expected_output.trim() : '';
    return [{ prompt: withInputs(prompt, strings(item.files), files), expected_output: expected, expectations }];
  });
  const queries = parse(files[QUERIES_PATH]);
  const list = (Array.isArray(queries) ? queries : []) as (Record<string, unknown> | null)[];
  const query = (should: boolean) =>
    list.filter((q) => q?.should_trigger === should && typeof q.query === 'string' && q.query.trim()).map((q) => (q!.query as string).trim());
  const trigger = query(true);
  const skip = query(false);
  if (!tasks.length && !trigger.length && !skip.length) return undefined;
  return { trigger, skip, ...(tasks.length ? { tasks } : {}), from: tasks.length ? EVALS_PATH : QUERIES_PATH };
}

export interface SkillTestsOptions {
  skill: string;
  /** What the skill is for, in the user's words; absent: the tasks come from the SKILL.md alone. */
  intent?: string;
  llm: LLM;
  signal?: AbortSignal;
}

/** Test tasks written from the skill's own SKILL.md; one retry when the answer has none. */
export async function writeSkillTests(opts: SkillTestsOptions): Promise<SkillTests> {
  const skill = opts.skill.trim();
  if (!skill) throw new PipelineError('There is no SKILL.md to write test tasks for.', 'skill-tests');
  const fields = readFrontmatter(skill)?.fields;
  const name = fields?.get('name') ?? '';
  const description = fields?.get('description') ?? '';
  const prompt = buildTestsPrompt(name, description, opts.intent?.trim() ?? '', `${skill}\n`);
  for (let attempt = 0; attempt < 2; attempt++) {
    if (opts.signal?.aborted) throw new PipelineError('Cancelled.', 'skill-tests');
    let tests: SkillTests | undefined;
    try {
      tests = parseTests(await opts.llm(prompt, { temperature: 0.3, json: true }));
    } catch (e) {
      if (opts.signal?.aborted) throw e;
      tests = undefined; // not JSON: the second try usually is
    }
    if (tests?.tasks?.length) return tests;
  }
  throw new PipelineError('The model wrote no test tasks for this skill. Try again or use another model.', 'skill-tests');
}
