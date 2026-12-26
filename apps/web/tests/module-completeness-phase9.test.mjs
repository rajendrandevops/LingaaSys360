import assert from 'node:assert/strict';
import { Buffer } from 'node:buffer';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { URL } from 'node:url';
import { runInNewContext } from 'node:vm';
import ts from 'typescript';

function load(relative, imports = {}) {
  const url = new URL(relative, import.meta.url);
  const source = readFileSync(url, 'utf8').replaceAll(
    'import.meta.url',
    JSON.stringify(url.href),
  );
  const exports = {};
  runInNewContext(
    ts.transpileModule(source, {
      compilerOptions: {
        module: ts.ModuleKind.CommonJS,
        target: ts.ScriptTarget.ES2022,
      },
    }).outputText,
    {
      exports,
      URL,
      require(name) {
        if (name in imports) return imports[name];
        throw Error('Unexpected dependency ' + name);
      },
    },
  );
  return exports;
}

function buildConfig() {
  return load('../vite.config.ts', {
    vite: { defineConfig: (value) => value },
    '@vitejs/plugin-react': { default: () => ({ name: 'react-fixture' }) },
    'node:fs': { readFileSync },
  }).default;
}

test('default production build disables bulk copying of public files', () => {
  assert.equal(buildConfig().build?.copyPublicDir, false);
});

test('published branding assets contain only approved byte-identical runtime files', () => {
  const plugin = buildConfig().plugins.find(
    (item) => item.name === 'published-brand-assets',
  );
  assert.ok(plugin);
  const emitted = [];
  plugin.generateBundle.call({ emitFile: (asset) => emitted.push(asset) });
  assert.deepEqual(emitted.map((x) => x.fileName).sort(), [
    'brand/lingaasys-infinity.png',
    'favicon-infinity.svg',
  ]);
  for (const asset of emitted) {
    assert.equal(asset.type, 'asset');
    const original = readFileSync(
      new URL('../public/' + asset.fileName, import.meta.url),
    );
    assert.equal(Buffer.compare(asset.source, original), 0);
  }
});

test('build hygiene preserves the existing same-origin API development proxy', () => {
  assert.equal(buildConfig().server.proxy['/api/v1'], 'http://127.0.0.1:8000');
});

test('shared module descriptions do not promise unavailable collection or session inventory', () => {
  const { pages } = load('../src/navigation.ts');
  assert.match(pages['live-view'].description, /unavailable/i);
  assert.match(pages.screenshots.description, /stored|unavailable/i);
  assert.match(pages['usb-events'].description, /stored|unavailable/i);
  assert.doesNotMatch(pages.account.description, /sessions/i);
});
