/** Progressive disclosure for a long SKILL.md: past SPLIT_AT body lines, the largest topic sections move into
 *  references/<topic>.md, one level deep, and SKILL.md keeps a pointer naming the Workflow step that needs each.
 *  Deterministic: the model writes the content, this only moves it, so nothing is dropped or reworded. */

/** Body length that triggers the split; the guide's limit is 500, and the split brings it back under this. */
export const SPLIT_AT = 400;
const TARGET = 300;
/** A section shorter than this stays: a pointer would save little and cost the agent a file read. */
const MIN_SECTION = 30;
/** The same for a subsection or a step's detail moved out of a section that stays. */
const MIN_BLOCK = 20;
/** The guide asks for a table of contents at the top of a reference file over 100 lines. */
const CONTENTS_AT = 100;
/** Sections the agent needs on every run: never moved whole (Workflow may lose long step details in pass 2). */
const KEEP = /^(quick start|rules|workflow|output format|scripts|additional resources)$/i;

interface Part { heading: string; lines: string[] }

/** Tracks code blocks line by line: true while the line is inside one or is its fence. A ``` inside a ```` block
 *  does not close it. */
function fenceTracker(): (line: string) => boolean {
  let fence = '';
  return (line) => {
    const marker = line.match(/^ {0,3}(`{3,}|~{3,})/)?.[1];
    if (!marker) return Boolean(fence);
    if (!fence) fence = marker;
    else if (marker[0] === fence[0] && marker.length >= fence.length && !line.trim().slice(marker.length)) fence = '';
    return true;
  };
}

/** The body as a preamble and its ## sections; a "## " inside a code block is text, not a heading. */
function parts(body: string): { preamble: string[]; sections: Part[] } {
  const preamble: string[] = [];
  const sections: Part[] = [];
  const inCode = fenceTracker();
  for (const line of body.split('\n')) {
    const heading = !inCode(line) ? line.match(/^## (.+)$/)?.[1] : undefined;
    if (heading) sections.push({ heading: heading.trim(), lines: [] });
    else (sections.at(-1)?.lines ?? preamble).push(line);
  }
  return { preamble, sections };
}

function slug(heading: string, taken: Set<string>): string {
  const base = heading.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 40).replace(/-$/, '') || 'topic';
  let name = base;
  for (let i = 2; taken.has(name); i++) name = `${base}-${i}`;
  taken.add(name);
  return name;
}

/** Headings `levels` up (### → ##), outside code blocks: the file's own title is the # line. */
function promote(lines: string[], levels = 1): string[] {
  const inCode = fenceTracker();
  return lines.map((line) => {
    if (inCode(line)) return line;
    const hashes = line.match(/^(#{2,6}) /)?.[1].length ?? 0;
    return hashes ? '#'.repeat(Math.max(2, hashes - levels)) + line.slice(hashes) : line;
  });
}

function subheadings(lines: string[]): string[] {
  const inCode = fenceTracker();
  return lines.filter((l) => !inCode(l) && /^## /.test(l)).map((l) => l.slice(3).trim());
}

function referenceFile(title: string, text: string[]): string {
  const body = trimBlank(text);
  const subs = subheadings(body);
  const contents = body.length > CONTENTS_AT && subs.length > 1
    ? ['## Contents', '', ...subs.map((s) => `- ${s}`), '']
    : [];
  return [`# ${title}`, '', ...contents, ...body, ''].join('\n');
}

function trimBlank(lines: string[]): string[] {
  let start = 0;
  let end = lines.length;
  while (start < end && !lines[start].trim()) start++;
  while (end > start && !lines[end - 1].trim()) end--;
  return lines.slice(start, end);
}

/** A Workflow line that starts a step: "- [ ] Step 2: …", "2. …", "- …" at the left margin. */
const STEP = /^(?:[-*] \[[ xX]\]|\d+[.)]|[-*])\s+\S/;

/** The step's own words, for a pointer and a file title: no checkbox, number, "Step 2:" or code marks. */
function stepText(line: string): string {
  const text = line.replace(/^(?:[-*] \[[ xX]\]|\d+[.)]|[-*])\s+/, '').replace(/^\**Step \d+\**:?\s*/i, '').replace(/[`*]/g, '').trim();
  return text.length > 60 ? text.slice(0, 57).replace(/\s+\S*$/, '') + '…' : text;
}

/** Where in the Workflow the agent first needs a topic: the first step line that names it, outside code. */
function stepFor(heading: string, workflow: string[] | undefined): number {
  if (!workflow) return -1;
  const stems = heading.toLowerCase().match(/[a-z]{4,}/g)?.map((w) => w.replace(/(?:ies|es|s)$/, '')) ?? [];
  if (!stems.length) return -1;
  const named = new RegExp(`\\b(?:${stems.join('|')})`, 'i');
  const inCode = fenceTracker();
  return workflow.findIndex((line) => !inCode(line) && STEP.test(line) && named.test(line));
}

/** The pointer that replaces a moved section: when to read the file, by the Workflow step that needs it. */
function pointer(heading: string, path: string, text: string[], step: string | null): string[] {
  const subs = subheadings(promote(text)).slice(0, 4);
  const covers = subs.length ? ` (${subs.join(', ')})` : '';
  const when = step ? `when you reach the step "${step}"` : `before any step that involves ${heading.toLowerCase()}`;
  return ['', `Read [${path}](${path}) ${when}: the ${heading.toLowerCase()} rules${covers} are there, not here.`, ''];
}

/** A section's parts that can move on their own: its ### subsections, or else its top-level steps with the
 *  indented detail under each. `head` is the line that stays in SKILL.md. */
function blocks(lines: string[]): { lead: string[]; blocks: { head: string; body: string[]; sub: boolean }[] } {
  const inCode = fenceTracker();
  const code = lines.map((l) => inCode(l));
  const sub = lines.some((l, i) => !code[i] && /^### /.test(l));
  const starts = (l: string, i: number) => !code[i] && (sub ? /^### /.test(l) : STEP.test(l));
  const lead: string[] = [];
  const out: { head: string; body: string[]; sub: boolean }[] = [];
  lines.forEach((line, i) => {
    if (starts(line, i)) out.push({ head: line, body: [], sub });
    else (out.at(-1)?.body ?? lead).push(line);
  });
  return { lead, blocks: out };
}

function dedent(lines: string[]): string[] {
  const indents = lines.filter((l) => l.trim()).map((l) => l.match(/^ */)![0].length);
  const cut = indents.length ? Math.min(...indents) : 0;
  return lines.map((l) => l.slice(Math.min(cut, l.match(/^ */)![0].length)));
}

export interface SplitSkill {
  skill: string;
  /** Path in the skill folder → content, e.g. "references/camera.md". */
  files: Record<string, string>;
}

/** Moves detail out of a long body into references/, in two passes until the body is under TARGET lines:
 *  first the largest topic sections, whole; then, if that is not enough, the long subsections or step details of
 *  the remaining sections (Workflow included; Quick start and Rules never). A body at or under SPLIT_AT lines,
 *  or one with nothing long enough to move, comes back unchanged with no files. */
export function splitLongSkill(markdown: string): SplitSkill {
  const front = markdown.match(/^---\r?\n[\s\S]*?\r?\n---(?:\r?\n|$)/);
  if (!front) return { skill: markdown, files: {} };
  const body = markdown.slice(front[0].length).replace(/\r\n/g, '\n');
  const count = (lines: string[]) => trimBlank(lines).length;
  let total = count(body.split('\n'));
  if (total <= SPLIT_AT) return { skill: markdown, files: {} };

  const { preamble, sections } = parts(body);
  const workflow = sections.find((s) => /^workflow$/i.test(s.heading));
  const files: Record<string, string> = {};
  const taken = new Set<string>();
  let changed = false;

  // Pass 1: whole topic sections, largest first.
  const topics = sections
    .filter((section) => !KEEP.test(section.heading) && count(section.lines) >= MIN_SECTION)
    .sort((a, b) => count(b.lines) - count(a.lines));
  for (const section of topics) {
    if (total <= TARGET) break;
    const path = `references/${slug(section.heading, taken)}.md`;
    const size = count(section.lines);
    files[path] = referenceFile(section.heading, promote(section.lines));
    const at = stepFor(section.heading, workflow?.lines);
    const step = at >= 0 && workflow ? stepText(workflow.lines[at]) : null;
    if (at >= 0 && workflow) workflow.lines[at] += ` Read [${path}](${path}) first.`;
    section.lines = pointer(section.heading, path, section.lines, step);
    total -= size - 1;
    changed = true;
  }

  // Pass 2: the long parts of what is left, Workflow included.
  const rest = sections
    .filter((section) => !/^(quick start|rules)$/i.test(section.heading) && !section.lines.some((l) => /^Read \[references\//.test(l)))
    .sort((a, b) => count(b.lines) - count(a.lines));
  for (const section of rest) {
    if (total <= TARGET) break;
    const { lead, blocks: parts } = blocks(section.lines);
    const movable = parts.filter((b) => count(b.body) >= MIN_BLOCK).sort((a, b) => count(b.body) - count(a.body));
    if (!movable.length) continue;
    for (const block of movable) {
      if (total <= TARGET) break;
      const title = block.sub ? block.head.replace(/^### /, '').trim() : stepText(block.head);
      const path = `references/${slug(`${section.heading} ${title}`, taken)}.md`;
      const size = count(block.body);
      files[path] = referenceFile(title, block.sub ? promote(block.body, 2) : dedent(block.body));
      const indent = block.body.find((l) => l.trim())?.match(/^ */)?.[0] || '  ';
      block.body = block.sub
        ? ['', `Read [${path}](${path}) before you start this part: its steps, settings and checks are there.`, '']
        : [`${indent}Read [${path}](${path}) for this step: its details and checks are there.`];
      total -= size - 1;
      changed = true;
    }
    section.lines = [...lead, ...parts.flatMap((b) => [b.head, ...b.body])];
  }
  if (!changed) return { skill: markdown, files: {} };

  const out = [...preamble, ...sections.flatMap((section) => [`## ${section.heading}`, ...section.lines])];
  return { skill: front[0] + out.join('\n').replace(/\n{3,}/g, '\n\n').replace(/\n*$/, '\n'), files };
}
