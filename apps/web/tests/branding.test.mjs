import { Buffer } from 'node:buffer';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import test from 'node:test';
import { URL } from 'node:url';
import { runInNewContext } from 'node:vm';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import ts from 'typescript';

const require = createRequire(import.meta.url);
function load(relative) {
  const exports = {};
  const source = readFileSync(new URL(relative, import.meta.url), 'utf8');
  const compiled = ts.transpileModule(source, {
    compilerOptions: {
      module: ts.ModuleKind.CommonJS,
      target: ts.ScriptTarget.ES2022,
      jsx: ts.JsxEmit.ReactJSX,
    },
  }).outputText;
  runInNewContext(compiled, {
    exports,
    require(name) {
      return name === '../lib/branding' ? branding : require(name);
    },
  });
  return exports;
}
const branding = load('../src/lib/branding.ts');
const { BrandLogo } = load('../src/components/ui.tsx');
const logo = readFileSync(
  new URL('../public/brand/lingaasys-infinity.png', import.meta.url),
);

test('product alias changes only the legacy default and preserves customer names', () => {
  assert.equal(branding.displayOrganizationName('LingaaSys360'), 'LingaaSys∞');
  assert.equal(branding.displayOrganizationName(''), 'LingaaSys∞');
  for (const name of ['Customer Org', 'LingaaSys360 Research', 'Company ∞'])
    assert.equal(branding.displayOrganizationName(name), name);
});
test('approved PNG remains byte-identical with its original dimensions', () => {
  assert.equal(
    createHash('sha256').update(logo).digest('hex'),
    '0f489c95c8db4158d6a6145b5a900f0b344711e35d4ee0de17a8dd18dd512c14',
  );
  assert.equal(logo.readUInt32BE(16), 2172);
  assert.equal(logo.readUInt32BE(20), 724);
});
test('full and collapsed branding use the complete original PNG and tagline', () => {
  for (const symbol of [false, true]) {
    const markup = renderToStaticMarkup(
      React.createElement(BrandLogo, { symbol }),
    );
    assert.match(markup, /brand-logo--official/);
    assert.match(markup, /src="\/brand\/lingaasys-infinity.png"/);
    assert.match(markup, /LingaaSys∞ — CREATING SYSTEMS FOR HUMANITY/);
    assert.match(markup, /width="2172" height="724"/);
    assert.doesNotMatch(markup, /lingaasys360-logo.png/);
  }
});
test('configured organization artwork and label retain their existing override', () => {
  const markup = renderToStaticMarkup(
    React.createElement(BrandLogo, {
      src: '/api/v1/public/organization/logo',
      organizationName: 'Customer Org',
    }),
  );
  assert.match(markup, /src="\/api\/v1\/public\/organization\/logo"/);
  assert.match(markup, /alt="Customer Org logo"/);
  assert.doesNotMatch(markup, /brand-logo--official/);
});
test('favicon embeds the unmodified PNG and HTML references the new product identity', () => {
  const svg = readFileSync(
    new URL('../public/favicon-infinity.svg', import.meta.url),
    'utf8',
  );
  const embedded = svg.match(/href="data:image\/png;base64,([^"]+)"/)[1];
  assert.deepEqual(Buffer.from(embedded, 'base64'), logo);
  assert.match(svg, /preserveAspectRatio="xMidYMid meet"/);
  const html = readFileSync(new URL('../index.html', import.meta.url), 'utf8');
  assert.match(html, /<title>LingaaSys∞<\/title>/);
  assert.match(html, /href="\/favicon-infinity.svg"/);
  assert.ok(
    readFileSync(new URL('../public/favicon.svg', import.meta.url)).length,
  );
});
