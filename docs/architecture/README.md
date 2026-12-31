# Project map

The [CLI](../../apps/cli/cli.ts), [MCP server](../../apps/mcp/server.ts) and [desktop bridge](../../apps/desktop/bridge/bridge.ts) call the same TypeScript modules. The Python app starts the bridge as a subprocess and exchanges JSON over standard input and output.

- [prompts](../../core/prompts/) turns the request into a brief, filters and selects techniques, then generates prompt variants and a zero-shot baseline.
- [providers](../../core/providers/) connects to the generator and resolves the model the prompt is written for. A named target uses its saved guidance.
- [context](../../core/context/) prepares attachments, outlines large inputs and separates input data from instructions.
- [skills](../../core/skills/) drafts, checks and evaluates skills.
- [shared](../../core/shared/) holds common types, JSON utilities and concurrency limits.

The desktop app keeps Qt components, views and settings in [ui](../../apps/desktop/ui/). [Services](../../apps/desktop/services/) handle local state, workers and system integration. Tests live beside the TypeScript modules and in [desktop/tests](../../apps/desktop/tests/).

## Prompt pipeline

```text
thoughts → brief → technique gate → selection → synthesis → prompt + zero-shot baseline
```

- `brief.ts` extracts goal, format, language, stakes, and call budget, asking up to 3 clarifying questions for missing facts.
- `catalog.ts` deterministically filters the 90 techniques in `knowledge/techniques/catalog.json` by type, status, task fit and budget before the model sees them (most come from The Prompt Report, the rest from Google's prompt engineering whitepaper and other papers in `knowledge/research/`).
- `select.ts` chooses the cheapest technique that fits and explains why cheaper ones fall short. `synthesize.ts` fills its template.
- With a named target (`claude`, `chatgpt`, `gemini`, `grok`, `hermes`, or one of the 20 open-weight models in `knowledge/open-models/`), synthesis uses only that target's saved official rules (`knowledge/providers/`, `knowledge/open-models/`).
- Pasted material is delimited as data, and prompts handling external input receive a data-not-instructions guard (`injection.ts`).

## Adding to it

- A model provider is one adapter in [llm.ts](../../core/providers/llm.ts).
- A technique goes into the [technique map and the build script](../../knowledge/techniques/README.md), then run `npm test`.
- A technique without a template is never selected, and one that needs more calls than the budget is filtered out.

## Runtime resources

The [standalone build](../../scripts/build/build-standalone.sh) stages tracked files with the same relative paths as the repository. When adding runtime data, check the RUNTIME list and verify the packaged bridge can load it. Personal settings, model weights and API keys stay outside the bundle.
