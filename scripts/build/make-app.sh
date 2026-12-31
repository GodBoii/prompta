#!/bin/bash
# Builds Prompta.app and Prompta.dmg with one command, on a Mac with nothing prepared:
#
#   ./scripts/build/make-app.sh
#
# Downloads pinned Node and Python into .build-tools/ (checked by SHA-256, about 1 GB with the packages, reused
# next time), installs the pinned dependencies there and runs build-standalone.sh. Nothing is installed outside
# this folder: delete .build-tools/ to undo. DICTATION=0 builds without the dictation runtime.
set -euo pipefail

NODE_VERSION=22.24.0
NODE_SHA256=3c50870c74752340f1413be9b5005f1b1d71dbbe8e1a890a9425568614a75b5b
UV_VERSION=0.14.0
UV_SHA256=9f29a3f22aff771cb5695eb5e3f77e359177e6d09ea0278b0aa3928ec6b63fb1
PYTHON_VERSION=3.12

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
TOOLS="$ROOT/.build-tools"

fail() { echo "✗ $1" >&2; exit 1; }

# fetch URL SHA256 DIR: unpacks a .tar.gz into DIR once; a wrong checksum or a broken download leaves nothing behind.
fetch() {
  local url="$1" sha="$2" dir="$3"
  [ -d "$dir" ] && return 0
  local tmp
  tmp="$(mktemp -d "$TOOLS/tmp.XXXXXX")"
  curl -fL --retry 3 --progress-bar -o "$tmp/archive.tar.gz" "$url" || { rm -rf "$tmp"; fail "Could not download $url"; }
  echo "$sha  $tmp/archive.tar.gz" | shasum -a 256 -c - >/dev/null 2>&1 || { rm -rf "$tmp"; fail "Wrong checksum: $url"; }
  mkdir "$tmp/out"
  tar -xzf "$tmp/archive.tar.gz" -C "$tmp/out" --strip-components 1
  mv "$tmp/out" "$dir"
  rm -rf "$tmp"
}

[ "$(uname -s)" = Darwin ] || fail "The app builds only on macOS."
[ "$(sysctl -n hw.optional.arm64 2>/dev/null || echo 0)" = 1 ] || fail "The app builds only on Apple Silicon (M1 or newer)."
xcode-select -p >/dev/null 2>&1 || fail "Apple's command line tools are missing. Run: xcode-select --install — then start this again."
git -C "$ROOT" rev-parse --git-dir >/dev/null 2>&1 || fail "Get the code with git clone: the build packs only files git tracks, so a ZIP download does not work."

mkdir -p "$TOOLS"
echo "1/4 Node $NODE_VERSION"
fetch "https://nodejs.org/dist/v$NODE_VERSION/node-v$NODE_VERSION-darwin-arm64.tar.gz" "$NODE_SHA256" "$TOOLS/node-$NODE_VERSION"
echo "2/4 Python $PYTHON_VERSION"
fetch "https://github.com/astral-sh/uv/releases/download/$UV_VERSION/uv-aarch64-apple-darwin.tar.gz" "$UV_SHA256" "$TOOLS/uv-$UV_VERSION"
UV="$TOOLS/uv-$UV_VERSION/uv"
export UV_PYTHON_INSTALL_DIR="$TOOLS/python" UV_CACHE_DIR="$TOOLS/cache" UV_NO_CONFIG=1
unset VIRTUAL_ENV PYTHONPATH PYTHONHOME
[ -x "$TOOLS/venv/bin/python3" ] \
  || "$UV" venv --quiet --managed-python --python "$PYTHON_VERSION" "$TOOLS/venv"

echo "3/4 Dependencies"
REQUIREMENTS=(-r "$ROOT/apps/desktop/requirements-dev.txt")
[ "${DICTATION:-1}" = 1 ] && REQUIREMENTS+=(-r "$ROOT/apps/desktop/requirements-voice.txt")
"$UV" pip install --quiet --python "$TOOLS/venv/bin/python3" "${REQUIREMENTS[@]}"

echo "4/4 App (a few minutes)"
# PyInstaller warns about optional and Windows-only modules even when all is well: the log is shown only on failure.
LOG="$TOOLS/build.log"
if ! PATH="$TOOLS/node-$NODE_VERSION/bin:$PATH" PYTHON="$TOOLS/venv/bin/python3" "$ROOT/scripts/build/build-standalone.sh" >"$LOG" 2>&1; then
  tail -n 40 "$LOG" >&2
  fail "The build failed. Full log: $LOG"
fi
sed -n '/^✓ built/,$p' "$LOG"
echo "Drag release/standalone/Prompta.app into Applications, or run: open release/standalone/Prompta.dmg"
