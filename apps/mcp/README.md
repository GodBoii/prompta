# Prompta MCP server

Lets any MCP-capable agent or chat client (Claude Code, Cursor, Cline, Claude Desktop, Codex…) call Prompta with the current conversation as context, or have it check a skill.

| Tool | Input | Returns |
|---|---|---|
| `suggest_next_prompts` | `context` (conversation), optional `goal`, `target`, `language`, `count` (1–5, default 3) | Ready-to-send next messages, each with a short title and why it fits the current state |
| `improve_prompt` | `request` (rough wish or draft), optional `context`, `target` (`auto` · `claude` · `chatgpt` · `gemini` · `grok` · `hermes`), `variants` (1–3), `execution_profile` (`universal` · `web` · `local` · `agent`), `agent_capabilities` (with `agent`: `web`, `files`, `code`, `integrations`) | A structured prompt built by the Prompta pipeline: official provider rules for a named target, the technique catalog for `auto` |
| `review_skill` | `path` (absolute: a SKILL.md or its folder) or `skill` (the text) with optional `files`; optional `intent` (what it is for), `surface` (`portable` · `claudeCode`) | A verdict (`accept` · `revise` · `reject`) and each failing item with a quote from the file, why and what to change, as in the app's Skill tab → Check. Read-only: the file is never changed |

`review_skill` with a `path` reads the folder's text files too, the way the app reads a dropped folder: it skips dependencies, build output, lock files, binaries and files that usually hold secrets (`.env`, `*.pem`, `id_rsa`…), follows no symlinks, and keeps at most 64 files. The reply says what it left out, since those files were not checked. It is one model call; the verdict comes from the marks in code, not from the model, and there is no overall score.

The server speaks MCP over stdio and has no dependencies beyond Node (it runs `.ts` directly, as the rest of the repo does).

## Model configuration

Set these in the client's MCP config (or in `.env.local` at the repo root):

| Variable | Default | Notes |
|---|---|---|
| `PROMPTA_PROVIDER` | `ollama` | `ollama`, `openai` (any OpenAI-compatible API), `gemini`, `anthropic` or `xai` |
| `PROMPTA_MODEL` | first **local** Ollama chat model | Set it explicitly: the automatic choice skips `:cloud` and embedding models but is otherwise arbitrary |
| `PROMPTA_API_KEY` | `OPENAI_API_KEY` / `GEMINI_API_KEY` / `ANTHROPIC_API_KEY` / `XAI_API_KEY` | Required for every provider except `ollama`; for a local server that ignores keys, set any value |
| `PROMPTA_BASE_URL` | provider default | e.g. LM Studio `http://localhost:1234` with `openai`, or `https://ollama.com` with `ollama` for Ollama Cloud without a local daemon (key in `PROMPTA_API_KEY` or `OLLAMA_API_KEY`) |

Context sent by the agent is trimmed to its newest ~12k characters, and common secrets (API keys, tokens, private keys, `password=` values) are redacted before it reaches the model. The context is treated as data: `<<<`/`>>>` markers inside it are neutralized so it cannot close its block and add a task of its own.

## Connect

With the desktop app, open **Settings → MCP server** and click **Install** next to your client. The server then uses the provider and model chosen in the app. If you move the app or the project folder, click **Update** or **Install** there again: the client keeps the old path.

Without the app, use the commands below. Claude Code, from the `prompta` folder:

```bash
claude mcp add prompta -e PROMPTA_MODEL=qwen3:8b -- node "$PWD/apps/mcp/server.ts"
```

Generations take tens of seconds on a local model, and a skill check can take minutes on a slow one; if the client times out, raise its tool timeout (for Claude Code: `MCP_TOOL_TIMEOUT=300000`).

Cursor (`~/.cursor/mcp.json`), Claude Desktop (`claude_desktop_config.json`) and most other clients:

```json
{
  "mcpServers": {
    "prompta": {
      "command": "node",
      "args": ["/absolute/path/to/prompta/apps/mcp/server.ts"],
      "env": { "PROMPTA_MODEL": "qwen3:8b" }
    }
  }
}
```

Then ask the agent things like "what should I ask next? use prompta", "improve this prompt with prompta for Claude" or "check this skill with prompta".

## Development

```bash
npm test          # includes apps/mcp/server.test.ts (protocol, tools, redaction, real stdio handshake)
npm run mcp       # start the server on stdio
```
