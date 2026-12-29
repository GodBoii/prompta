# Project map

The [CLI](../../apps/cli/cli.ts), [MCP server](../../apps/mcp/server.ts) and [desktop bridge](../../apps/desktop/bridge/bridge.ts) call the same TypeScript modules. The Python app starts the bridge as a subprocess and exchanges JSON over standard input and output.

- [prompts](../../core/prompts/) turns the request into a brief, filters and selects techniques, then generates prompt variants and a zero-shot baseline.
- [providers](../../core/providers/) connects to the generator and resolves the model the prompt is written for. A named target uses its saved guidance.
- [context](../../core/context/) prepares attachments, outlines large inputs and separates input data from instructions.
- [skills](../../core/skills/) drafts, checks and evaluates skills.
- [shared](../../core/shared/) holds common types, JSON utilities and concurrency limits.

The desktop app keeps Qt components, views and settings in [ui](../../apps/desktop/ui/). [Services](../../apps/desktop/services/) handle local state, workers and system integration. Tests live beside the TypeScript modules and in [desktop/tests](../../apps/desktop/tests/).

## Runtime resources

The [standalone build](../../scripts/build/build-standalone.sh) stages tracked files with the same relative paths as the repository. When adding runtime data, check the RUNTIME list and verify the packaged bridge can load it. Personal settings, model weights and API keys stay outside the bundle.
