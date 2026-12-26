import assert from 'node:assert/strict';
import { Buffer } from 'node:buffer';
import console from 'node:console';
import { createHash, webcrypto } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';
import test from 'node:test';
import { clearTimeout, setTimeout } from 'node:timers';
import { URL, URLSearchParams } from 'node:url';
import ts from 'typescript';

const { Headers, AbortController, DOMException, FormData, Response } =
  globalThis;

function load(file, globals = {}) {
  const source = readFileSync(
    new URL('../src/' + file, import.meta.url),
    'utf8',
  ).replaceAll('import.meta.env', '({DEV:false})');
  const output = ts.transpileModule(source, {
    compilerOptions: {
      target: ts.ScriptTarget.ES2022,
      module: ts.ModuleKind.CommonJS,
    },
  }).outputText;
  const exports = {};
  runInNewContext(output, {
    exports,
    URL,
    URLSearchParams,
    Headers,
    AbortController,
    DOMException,
    FormData,
    console,
    crypto: webcrypto,
    ...globals,
  });
  return exports;
}
function client(content, header, status = 200) {
  const errors = load('lib/api/errors.ts');
  return load('lib/api/client.ts', {
    setTimeout,
    clearTimeout,
    window: {
      location: { origin: 'https://synthetic.test' },
      sessionStorage: { getItem: () => null, removeItem() {}, setItem() {} },
    },
    require: (name) =>
      name === './errors' ? errors : { challengeExpired: () => false },
    fetch: async (_, options) => {
      assert.equal(options.credentials, 'include');
      assert.equal(options.cache, 'no-store');
      return new Response(content, {
        status,
        headers: { 'X-LingaaSys360-Agent-SHA256': header },
      });
    },
  }).api;
}
const body = 'SYNTHETIC BYTES - NOT AN INSTALLER';
const digest = createHash('sha256').update(body).digest('hex');
const metadata = {
  sha256: digest,
  size: Buffer.byteLength(body),
  filename: 'Synthetic-LAB.msi',
};
test('actual blob bytes are checked before exposing a download', async () => {
  const result = await client(body, digest).downloadAgentArtifact(
    'synthetic',
    metadata,
  );
  assert.equal(await result.blob.text(), body);
  assert.equal(result.filename, metadata.filename);
});
for (const variant of ['body', 'header', 'size', 'filename', 'unauthorized']) {
  test('download refuses ' + variant, async () => {
    const expected = { ...metadata };
    if (variant === 'size') expected.size++;
    if (variant === 'filename') expected.filename = '../../unsafe.exe';
    const api = client(
      variant === 'body' ? 'CORRUPT' : body,
      variant === 'header' ? '0'.repeat(64) : digest,
      variant === 'unauthorized' ? 403 : 200,
    );
    await assert.rejects(api.downloadAgentArtifact('synthetic', expected));
  });
}
