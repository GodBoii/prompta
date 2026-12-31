# Contributing to Prompta

Bug reports, fixes and small features are welcome. New here? Start with an issue labelled [good first issue](https://github.com/KazKozDev/prompta/labels/good%20first%20issue) or [help wanted](https://github.com/KazKozDev/prompta/labels/help%20wanted). Leave a comment before you start so that two people do not do the same work. For a larger change, open an issue first.

## Set up

You need Node.js 22.18+. The core, CLI and MCP server run from TypeScript source with no build step.

```bash
git clone https://github.com/KazKozDev/prompta.git
cd prompta
npm ci
npm test
```

The tests run offline and need no API key. To try a change with a real model, see the [CLI guide](docs/guides/cli.md).

The desktop app also needs macOS and Python 3.12. See the [desktop guide](apps/desktop/README.md).

## Find your way around

The [project map](docs/architecture/README.md) explains the modules and how a request moves through them.

## Before you open a pull request

Run the checks for the part you changed.

**TypeScript or knowledge files:**

```bash
npm test && npm run typecheck && python3 scripts/maintenance/validate.py
```

**Desktop app** (the first two lines are needed once):

```bash
python3.12 -m venv .venv && source .venv/bin/activate
python3 -m pip install -r apps/desktop/requirements-dev.txt
ruff format . && ruff check .
cd apps/desktop && python3 -m mypy && QT_QPA_PLATFORM=offscreen python3 -m pytest -q
```

Then check that:

- New behavior has a test. Tests sit next to the TypeScript modules and in `apps/desktop/tests/`.
- The change adds no npm runtime dependency. The project has none.
- Files in `snapshots/` folders and other saved official guides are unedited. They are copies of the originals, and many are checked by hash.
- The docs match the new behavior.
- No API keys or personal data are in the diff.

## Pull requests

Fork the repository, work on a branch and keep each pull request to one change. Say what changed, why, and how you checked it, and link the issue (`Fixes #1`). CI runs the TypeScript and knowledge checks on Ubuntu, and the desktop checks and app build on macOS.

By contributing, you agree that your work is released under the [MIT License](LICENSE).
