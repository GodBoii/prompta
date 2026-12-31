# Prompta — Prompt generator for Claude, GPT & MCP

Turn a rough, stream-of-thoughts request into a structured prompt—or a `SKILL.md`—and compare it against a zero-shot baseline.

Unlike generic prompt templates, Prompta compiles prompts from a 90-technique catalog or dated snapshots of official provider guides (`claude`, `chatgpt`, `gemini`, `grok`, `hermes`, and 20 open-weight models), listing the exact rule IDs and source links used.

![Prompta turns a rough request about customer reviews into up to five prompts and shows how to tailor them to your AI model](docs/assets/demo.gif)

90 cataloged techniques · 20 open-weight model guides · macOS app, CLI & MCP · MIT

---

## Download for Mac

**[Download Prompta.dmg](https://github.com/KazKozDev/prompta/releases/latest/download/Prompta.dmg)** (about 150 MB, Apple Silicon, macOS 13.5 or newer)

Open it and drag Prompta into Applications. The app is not notarized by Apple, so macOS blocks the first launch: open **System Settings → Privacy & Security** and click **Open Anyway**.

Or build the same app yourself with one command. It downloads its own Python and Node into the project folder and installs nothing else on your Mac:

```bash
git clone https://github.com/KazKozDev/prompta.git
cd prompta
./scripts/build/make-app.sh
```

The result is `release/standalone/Prompta.app`. You need Apple's command line tools (`xcode-select --install`) and about 2 GB of free space.

## Quick start

To run from source, you need Node.js 22.18+ and, for the macOS desktop app, Python 3.12. The CLI and MCP server need only Node.js and a model provider (either an API key or a local Ollama daemon).

```bash
git clone https://github.com/KazKozDev/prompta.git
cd prompta
python3 -m pip install -r apps/desktop/requirements.txt
python3 apps/desktop/app.py
```

Pick a provider and model in **Settings**. For CLI usage through a local Ollama daemon (no API key; the `:cloud` model below needs `ollama signin`, or use any local chat model):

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

This is an excerpt: the full output also has the generated prompt and the zero-shot baseline. That run took 43 s. Output depends on the model you choose. Flags and API keys for other providers are in the [CLI guide](docs/guides/cli.md).

To connect the MCP server to Claude Code (exposes `improve_prompt`, `suggest_next_prompts`, and `review_skill`):

```bash
claude mcp add prompta -e PROMPTA_MODEL=deepseek-v4.1-flash:cloud -- node /absolute/path/to/prompta/apps/mcp/server.ts
```

## Build a `SKILL.md`

The desktop app's **Skill** tab turns the same kind of rough request, plus any project files you drop in, into a reusable `SKILL.md`. Each draft is checked by code against rules from the saved docs. See the [desktop guide](apps/desktop/README.md).

## How it works

```text
thoughts → brief → technique gate → selection → synthesis → prompt + zero-shot baseline
```

Code filters the catalog by task type, status and call budget, then the model picks the cheapest technique that fits and says why cheaper ones fall short. With a named target, synthesis uses only that target's saved official rules. Details are in the [architecture notes](docs/architecture/README.md).

## Limitations

- The desktop app is macOS only. The standalone build is for Apple Silicon and is not notarized.
- The CLI has no target flag; named targets are available in the desktop app and MCP server.
- One request runs at a time, taking tens of seconds to about a minute depending on the model.
- Provider rules are dated snapshots. A weekly job reports upstream changes for Claude, ChatGPT, Gemini and Grok but does not update the rules. Hermes and open-weight guides are not covered.

## Development

```bash
npm ci
npm test && npm run typecheck && python3 scripts/maintenance/validate.py
```

Want to help? See [CONTRIBUTING.md](CONTRIBUTING.md) and the [good first issues](https://github.com/KazKozDev/prompta/labels/good%20first%20issue).

---

<div align="center">

<p align="left"><img src="docs/assets/app-window.png" width="68%" align="middle" alt="Prompta desktop app: the request form on the left and an empty result area on the right"><img src="docs/assets/spacer.png" width="3.8%" align="middle" alt=""><img src="docs/assets/icon-animation.gif" width="24%" align="middle" alt="Animated Prompta app icon"></p>

<br>

![macOS](https://img.shields.io/badge/macOS-333?style=flat-square&logo=apple&logoColor=fff)
![Linux](https://img.shields.io/badge/Linux-333?style=flat-square&logo=linux&logoColor=fff)
![CI](https://img.shields.io/github/actions/workflow/status/KazKozDev/prompta/ci.yml?style=flat-square&label=CI&color=333)
![Node](https://img.shields.io/badge/Node-22.18+-333?style=flat-square&logo=node.js&logoColor=fff)
![Python](https://img.shields.io/badge/Python-3.12-333?style=flat-square&logo=python&logoColor=fff)
![License](https://img.shields.io/badge/License-MIT-333?style=flat-square)
![Version](https://img.shields.io/badge/Version-0.1.1-333?style=flat-square)

[Issues](https://github.com/KazKozDev/prompta/issues) · [LICENSE](LICENSE) · [Desktop guide](apps/desktop/README.md) · [CLI guide](docs/guides/cli.md) · [MCP guide](apps/mcp/README.md) · [LinkedIn](https://www.linkedin.com/in/kazkozdev/)

</div>
