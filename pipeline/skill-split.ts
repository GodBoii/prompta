/** Progressive disclosure for a long SKILL.md: past SPLIT_AT body lines, the largest topic sections move into
 *  references/<topic>.md, one level deep, and SKILL.md keeps a one-line pointer saying when to read each.
 *  Deterministic: the model writes the content, this only moves it, so nothing is dropped or reworded. */

/** Body length that triggers the split; the guide's limit is 500, and the split brings it back under this. */
export const SPLIT_AT = 400;
const TARGET = 300;
/** A section shorter than this stays: a pointer would save little and cost the agent a file read. */
const MIN_SECTION = 30;
/** The guide asks for a table of contents at the top of a reference file over 100 lines. */
const CONTENTS_AT = 100;
/** Sections the agent needs on every run: Quick start, Rules and Workflow never move. */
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

/** Headings one level up (### → ##), outside code blocks: the file's own title is the # line. */
function promote(lines: string[]): string[] {
  const inCode = fenceTracker();
  return lines.map((line) => (!inCode(line) && /^#{3,6} /.test(line) ? line.slice(1) : line));
}

function subheadings(lines: string[]): string[] {
  const inCode = fenceTracker();
  return lines.filter((l) => !inCode(l) && /^## /.test(l)).map((l) => l.slice(3).trim());
}

function referenceFile(heading: string, text: string[]): string {
  const body = promote(text);
  const subs = subheadings(body);
  const contents = body.length > CONTENTS_AT && subs.length > 1
    ? ['## Contents', '', ...subs.map((s) => `- ${s}`), '']
    : [];
  return [`# ${heading}`, '', ...contents, ...trimBlank(body), ''].join('\n');
}

function trimBlank(lines: string[]): string[] {
  let start = 0;
  let end = lines.length;
  while (start < end && !lines[start].trim()) start++;
  while (end > start && !lines[end - 1].trim()) end--;
  return lines.slice(start, end);
}

function pointer(heading: string, path: string, text: string[]): string[] {
  const subs = subheadings(promote(text)).slice(0, 4);
  const covers = subs.length ? ` (${subs.join(', ')})` : '';
  return ['', `Read [${path}](${path}) before any step that involves ${heading.toLowerCase()}${covers}: the full rules are there, not here.`, ''];
}

export interface SplitSkill {
  skill: string;
  /** Path in the skill folder → content, e.g. "references/camera.md". */
  files: Record<string, string>;
}

/** Moves the largest topic sections of a long body into references/; a body at or under SPLIT_AT lines,
 *  or one with no topic section long enough to move, comes back unchanged with no files. */
export function splitLongSkill(markdown: string): SplitSkill {
  const front = markdown.match(/^---\r?\n[\s\S]*?\r?\n---(?:\r?\n|$)/);
  if (!front) return { skill: markdown, files: {} };
  const body = markdown.slice(front[0].length).replace(/\r\n/g, '\n');
  const count = (lines: string[]) => trimBlank(lines).length;
  let total = count(body.split('\n'));
  if (total <= SPLIT_AT) return { skill: markdown, files: {} };

  const { preamble, sections } = parts(body);
  const candidates = sections
    .map((section, index) => ({ section, index, size: count(section.lines) }))
    .filter(({ section, size }) => !KEEP.test(section.heading) && size >= MIN_SECTION)
    .sort((a, b) => b.size - a.size);
  const files: Record<string, string> = {};
  const moved = new Map<number, string>();
  const taken = new Set<string>();
  for (const { section, index, size } of candidates) {
    if (total <= TARGET) break;
    const path = `references/${slug(section.heading, taken)}.md`;
    files[path] = referenceFile(section.heading, section.lines);
    moved.set(index, path);
    total -= size - 1;
  }
  if (!moved.size) return { skill: markdown, files: {} };

  const out = [...preamble];
  sections.forEach((section, index) => {
    const path = moved.get(index);
    out.push(`## ${section.heading}`, ...(path ? pointer(section.heading, path, section.lines) : section.lines));
  });
  return { skill: front[0] + out.join('\n').replace(/\n{3,}/g, '\n\n').replace(/\n*$/, '\n'), files };
}
