# Prompta desktop app

A PyQt6 window over the same TypeScript pipeline as the CLI and MCP server. The UI collects the request
and draws the result; `bridge/bridge.ts` passes JSON to the pipeline and back, so no pipeline logic lives in Python.

## Run

You need Node.js 22.18+ and Python 3.12. From the repository root:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r apps/desktop/requirements.txt
python apps/desktop/app.py
```

To get an app you can open from Finder, run this in the same environment. It is a launcher over the sources and
stops working if you move the project folder or delete `.venv`:

```bash
./scripts/build/build-app.sh && open release/Prompta.app
```

## Prompt and Skill tabs

The desktop app has two tabs: **Prompt** (one-task prompt for any chat) and **Skill** (a reusable `SKILL.md` procedure in either portable format for Claude apps/API/Claude Code, or Claude Code only).

Both tabs accept typed or locally dictated requests (Whisper model, ~490 MB, downloaded once in **Settings → Dictation**). You can also drop project files or a folder as reference material: git-ignored files and common secret files are skipped, and detected secrets in the rest are redacted.

Each `SKILL.md` draft is built from the saved docs in `knowledge/skills/`, checked deterministically by `skill-validate.ts`, and repaired in at most one pass.

## Standalone app (to give to others)

```bash
./scripts/build/make-app.sh
```

This needs nothing prepared except Apple's command line tools: it downloads pinned Node and Python into
`.build-tools/`, installs the dependencies there and runs `build-standalone.sh`. Delete `.build-tools/` to undo.

To use your own Python and Node instead, run `./scripts/build/build-standalone.sh`. It needs
`python3 -m pip install -r apps/desktop/requirements-dev.txt -r apps/desktop/requirements-voice.txt` and an official Node build (nodejs.org; a Homebrew node links Homebrew libraries and is refused).

Both build `release/standalone/Prompta.app` and `Prompta.dmg` with their own Python, PyQt6 and Node: the Mac they
run on needs nothing installed. CI builds the same dmg as the `Prompta-dmg` artifact.

- Apple Silicon only; the minimum macOS is read from the bundled binaries (13.0 now).
- Signed ad hoc, not notarized (that needs an Apple Developer account). On another Mac the first launch
  is blocked: System Settings → Privacy & Security → **Open Anyway**.
- Dictation: the Whisper runtime is bundled, the model (~490 MB) is not. **Settings → Dictation** downloads it
  once into `~/Library/Application Support/Prompta/models`. `DICTATION=0 ./scripts/build/make-app.sh` builds
  without the runtime.
- MCP installs point into the app bundle: keep it in /Applications, reinstall after moving it.

## Releasing

One version for the whole project: `APP_VERSION` in `apps/desktop/app.py` and `version` in `package.json`
(`tests/test_version.py` keeps them and the other copies equal). To publish:

1. Bump both to the new version, run the test to find the other copies, and commit.
2. Tag the commit `v<version>` (for example `git tag v0.2.0`) and push the tag.

`.github/workflows/release.yml` then checks the tag against both versions, runs the tests, builds the standalone
dmg and attaches it to a GitHub release with generated notes.

## Development

The app runs from source: edit the code and relaunch, no rebuild needed. Rebuild the bundle only to get
the microphone helper (see dictation below).

Only one copy runs at a time: launching again brings the open window forward.

Checks, the same as CI (tools from `apps/desktop/requirements-dev.txt`):

```bash
ruff format . && ruff check .
```

```bash
cd apps/desktop && python3 -m mypy && QT_QPA_PLATFORM=offscreen python3 -m pytest -q
```

Screens without showing a window — the main window with a demo result and every Settings tab, in a
throwaway HOME (no history, settings, Keychain or network), so the pictures are the same on every run:

```bash
python3 apps/desktop/screenshots.py /tmp/prompta-screens
```

CI uploads the same set as the `screens` artifact of the `app-bundle` job.
`python3 apps/desktop/app.py --screenshot /tmp/app.png` renders the main window with your own settings and the live catalog.

The bridge is tested from the repository root with `npm test`.

## Files

| File | Role |
| --- | --- |
| `app.py` | Main window `PromptaWindow`: input, settings, result, wiring |
| `ui/views/history_view.py` · `services/history.py` | History in the window; local SQLite store and retention policy |
| `ui/views/result_view.py` | Result layout: collapsible blocks, chips, captions |
| `ui/components/controls.py` · `ui/components/widgets.py` | Dropdowns, technique cards, variant picker, editors, dictation button |
| `services/workers.py` | Background threads: bridge calls, model and technique loading |
| `assets/styles/app.qss` · `theme.py` | The one stylesheet (every widget rule); `theme.py` loads it, plus prompt targets and chat URLs |
| `services/single_instance.py` | Keeps one running copy; a second launch brings it forward |
| `screenshots.py` | Offscreen PNGs of the main screens (local check and CI artifact) |
| `services/keychain.py` | API keys in the macOS login Keychain via `security` (stdin, never argv) |
| `ui/views/library.py` · `ui/settings/mcp_settings.py` | Settings → Library and Settings → MCP server |
| `voice_input.py` · `mic_helper.c` | Whisper dictation worker and the `prompta-mic` microphone helper |
| `services/dictation.py` | Settings → Dictation: model download (pinned, size-checked), where the worker runs from |
| `services/qt_log.py` | Filters two known Qt accessibility messages |
| `bridge/bridge.ts` | JSON on stdin → JSON on stdout, a wrapper over `core/` |
| `scripts/build/build-app.sh` · `make_icon.py` | Builds `release/Prompta.app` (a launcher over the sources) and its icon |
| `scripts/build/make-app.sh` · `build-standalone.sh` | One-command build with its own tools, and the build itself: makes the self-contained `release/standalone/Prompta.app` and `.dmg` |

## Keys and history

- Keys stay in memory unless **Remember in Keychain** is on; then each provider's key is one Keychain
  item under the service `Prompta`.
- History is in `~/Library/Application Support/Prompta/history.sqlite3`, readable only by your account,
  without API keys. **Settings → History** sets size and age limits and has **Delete all history…**,
  which removes the database file. `PROMPTA_HISTORY_MAX` and `PROMPTA_HISTORY_DAYS` override it.

## Local Whisper dictation

Click the microphone in Thoughts to record, click again to stop and transcribe. After five
minutes recording stops by itself and is transcribed. Whisper detects the language and appends text to the
thoughts. Audio stays in memory and nothing is uploaded by the dictation worker.

The model is downloaded on demand: the first click on the microphone opens **Settings → Dictation**, which
fetches `Systran/faster-whisper-small` (one pinned revision, ~490 MB) into
`~/Library/Application Support/Prompta/models/whisper-small`. A download counts only when every file has its
exact size; **Remove model** deletes it. The standalone app carries the Whisper runtime and runs the worker
as itself (`Prompta --voice-worker`).

From source the runtime is a setup step (Python 3.12):

```sh
python3.12 -m venv --system-site-packages .venv-whisper
.venv-whisper/bin/python -m pip install -r apps/desktop/requirements-voice.txt
```

A model already in `.whisper-models/small` (the earlier setup) is used as is.

Build the bundle once (`./scripts/build/build-app.sh`): it compiles `prompta-mic`, which carries the
microphone usage text the system Python lacks. Without it macOS records silence and never asks for
permission. Model weights and dependencies are not in Git.

## Console noise

macOS accessibility features poll text fields, and Qt 6 may print hundreds of lines like
`QTextCursor::setPosition: Position 'N' out of range` and `qt.accessibility.table: Cell requested … out of bounds`.
They do not affect the app; `services/qt_log.py` hides only these two. Full Qt output:
`PROMPTA_QT_DEBUG=1 python3 apps/desktop/app.py`.
