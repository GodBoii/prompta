# Prompta — Prompt generator for Claude, ChatGPT, Gemini, Grok and MCP

Turn a rough, stream-of-thoughts request into a structured prompt—or a `SKILL.md`—and compare it against a zero-shot baseline.

Unlike generic prompt templates, Prompta compiles prompts from a 90-technique catalog or dated snapshots of official provider guides (`claude`, `chatgpt`, `gemini`, `grok`, `hermes`, and 20 open-weight models), listing the exact rule IDs and source links used.

https://github.com/user-attachments/assets/a0e466d1-8abf-4098-8850-2ec7262cec62

90 cataloged techniques · 20 open-weight model guides · macOS app, CLI & MCP · MIT

---

## Quick start

Requires Node.js 22.18+ and Python 3.12 (for the macOS desktop app). The CLI and MCP server need only Node.js and a model provider (either an API key or a local Ollama daemon).

```bash
git clone https://github.com/KazKozDev/prompta.git
cd prompta
python3 -m pip install -r desktop/requirements.txt
python3 desktop/app.py
```

Pick a provider and model in **Settings**. For CLI usage through a local Ollama daemon (no API key required):

```bash
npm run pipeline -- "sort support emails into billing/shipping/returns, strict JSON" --provider ollama --model deepseek-v4.1-flash:cloud
```

```text
Task: Classify support emails into billing, shipping, or returns and return strict JSON.
Type: classification | language: en | stakes: medium
Technique: Few-shot (one-shot) (few_shot), confidence 86%
Why not cheaper: zero_shot is cheaper but cannot reliably enforce the strict JSON schema ...
Usage: 4 calls, tokens 5212 → 10632
Warnings: Prompt-injection guard added: input material is treated as data
Filtered out before selection: 80 techniques
```

That run took 43 s. Output depends on the model you choose.

To connect the MCP server to Claude Code (exposes `improve_prompt`, `suggest_next_prompts`, and `review_skill`):

```bash
claude mcp add prompta -e PROMPTA_MODEL=deepseek-v4.1-flash:cloud -- node /absolute/path/to/prompta/mcp/server.ts
```

## Build a `SKILL.md` in the desktop app

The desktop app has two tabs: **Prompt** (one-task prompt for any chat) and **Skill** (a reusable `SKILL.md` procedure in either portable format for Claude apps/API/Claude Code, or Claude Code only).

Both tabs accept typed or locally dictated requests (Whisper model, ~490 MB, downloaded once in **Settings → Dictation**). You can also drop project files or a folder as reference material: git-ignored files and common secret files are skipped, and detected secrets in the rest are redacted.

Each `SKILL.md` draft is built from the saved docs in `skill_rules/`, checked deterministically by `skill-validate.ts`, and repaired in at most one pass.

## How it works

```text
thoughts → brief → technique gate → selection → synthesis → prompt + zero-shot baseline
```

- `brief.ts` extracts goal, format, language, stakes, and call budget, asking up to 3 clarifying questions for missing facts.
- `catalog.ts` deterministically filters the 90 techniques in `catalog/catalog.json` by type, status, and budget before the model sees them (70 from The Prompt Report, 15 from Google's prompt engineering whitepaper, the rest from `archive-org-prompting/`).
- `select.ts` chooses the cheapest technique that fits and explains why cheaper ones fall short. `synthesize.ts` fills its template.
- With a named target (`claude`, `chatgpt`, `gemini`, `grok`, `hermes`, or one of the 20 open-weight models in `open_model_prompt_guides/`), synthesis uses only that target's saved official rules (`*_prompt_rules/`, `hermes_agent_prompt_guides/`, `open_model_prompt_guides/`).
- Pasted material is delimited as data, and prompts handling external input receive a data-not-instructions guard (`injection.ts`).

## Configuration

### CLI flags

| Flag | Default | What it does |
|---|---|---|
| `--provider` | `gemini` | Model provider: `gemini`, `openai`, `ollama`, `anthropic`, `xai` |
| `--model` | `gemini-2.5-flash` | Generator model name |
| `--budget N` | from brief | Max model calls a technique may use |
| `--deterministic` | off | Fill the template without a synthesis call |
| `--execution-profile` | `universal` | Target environment: `universal`, `web`, `local`, `agent` |
| `--agent-capabilities` | none | Comma list with `agent`: `web,files,code,integrations` |
| `--json` | off | Print the full result object as JSON |

### Environment variables

Keys are read from the environment or `.env.local` in the repo root.

| Variable | Required | Default | What it does |
|---|---|---|---|
| `GEMINI_API_KEY` | When `--provider gemini` | — | Google Gemini API key |
| `OPENAI_API_KEY` | When `--provider openai` | — | OpenAI API key |
| `ANTHROPIC_API_KEY` | When `--provider anthropic` | — | Anthropic API key |
| `XAI_API_KEY` | When `--provider xai` | — | xAI API key |
| `OLLAMA_HOST` | No | local daemon | Custom Ollama server URL |
| `OLLAMA_API_KEY` | For direct ollama.com API | — | Ollama cloud API key |
| `PROMPTA_PROVIDER` | No | `ollama` | MCP server provider |
| `PROMPTA_MODEL` | No | — | MCP server generator model |
| `PROMPTA_API_KEY` | No | — | MCP server API key |
| `PROMPTA_BASE_URL` | No | — | MCP server custom base URL |

## Requirements

- **Node.js 22.18+** — runs TypeScript directly with no build step and no npm runtime dependencies.
- **Python 3.12** — desktop app only (`desktop/requirements.txt` installs pinned PyQt6).
- **macOS** — desktop app only. Offline tests run on Ubuntu in CI; desktop tests and bundle builds run on macOS.

## Limitations

- The desktop app is macOS only; Windows is untested.
- `./desktop/build_standalone.sh` produces an ad-hoc signed, unnotarized Apple Silicon `.app` and `.dmg`, so another Mac requires allowing first launch in **Privacy & Security**.
- The CLI has no target flag; named provider/model targets are available in the desktop app and MCP server.
- One request runs at a time, taking tens of seconds to about a minute depending on the model.
- Rule sets are dated snapshots (`source-drift.yml` reports upstream changes weekly but does not rewrite snapshots automatically).
- History is stored locally in `~/Library/Application Support/Prompta/history.sqlite3` without API keys. API keys are saved to the macOS Keychain only if **Remember in Keychain** is enabled.

<details>
<summary>From source, tests, layout</summary>

### Tests and checks

```bash
npm ci
npm test && npm run typecheck && python3 catalog/validate.py
git config core.hooksPath .githooks
```

### Layout

- `pipeline/` — core TypeScript pipeline (`cli.ts`, `brief.ts`, `select.ts`, `synthesize.ts`, `llm.ts`)
- `catalog/` — 90-technique catalog and `validate.py`
- `*_prompt_rules/`, `hermes_agent_prompt_guides/`, `open_model_prompt_guides/` — dated official snapshots and rules (20 open-weight models)
- `skill_rules/` — official docs and rules for the **Skill** tab (`agent_rules/` and `instructions_rules/` remain in the repo as pipeline modules without desktop tabs)
- `desktop/` — PyQt6 macOS window; `bridge.ts` passes JSON between Python and the pipeline
- `mcp/server.ts` — MCP server (`improve_prompt`, `suggest_next_prompts`, `review_skill`)
- `eval/` — live evaluation suite (28 tasks in `tasks.json`), rubric judge, and regression gate

</details>

---

<div align="center">

![macOS](https://img.shields.io/badge/macOS-333?style=flat-square&logo=apple&logoColor=fff)
![Linux](https://img.shields.io/badge/Linux-333?style=flat-square&logo=linux&logoColor=fff)
![CI](https://img.shields.io/github/actions/workflow/status/KazKozDev/prompta/ci.yml?style=flat-square&label=CI&color=333)
![Node](https://img.shields.io/badge/Node-22.18+-333?style=flat-square&logo=node.js&logoColor=fff)
![Python](https://img.shields.io/badge/Python-3.12-333?style=flat-square&logo=python&logoColor=fff)
![License](https://img.shields.io/badge/License-MIT-333?style=flat-square)
![Version](https://img.shields.io/badge/Version-0.1.0-333?style=flat-square)

[Issues](https://github.com/KazKozDev/prompta/issues) · [LICENSE](LICENSE) · [Desktop guide](desktop/README.md) · [MCP guide](mcp/README.md) · [LinkedIn](https://www.linkedin.com/in/kazkozdev/)

</div>
