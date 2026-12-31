import test from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const cli = fileURLToPath(new URL('./cli.ts', import.meta.url));
const run = (...args: string[]) => spawnSync(process.execPath, [cli, ...args], { encoding: 'utf8', timeout: 20_000 });

test('asks for both provider and model when neither is given', () => {
  const { status, stderr } = run('sort emails');
  assert.equal(status, 2);
  assert.match(stderr, /missing --provider and --model/);
  assert.match(stderr, /ollama/);
});

test('asks for a model when only the provider is given', () => {
  const { status, stderr } = run('sort emails', '--provider', 'ollama');
  assert.equal(status, 2);
  assert.match(stderr, /missing --model/);
});

test('asks for a provider when only the model is given', () => {
  const { status, stderr } = run('sort emails', '--model', 'qwen3:8b');
  assert.equal(status, 2);
  assert.match(stderr, /missing --provider/);
});

test('treats a flag without a value as missing', () => {
  const { status, stderr } = run('sort emails', '--provider', 'ollama', '--model');
  assert.equal(status, 2);
  assert.match(stderr, /missing --model/);
});

test('rejects an unknown provider', () => {
  const { status, stderr } = run('sort emails', '--provider', 'nope', '--model', 'x');
  assert.equal(status, 2);
  assert.match(stderr, /unknown provider nope/);
});
