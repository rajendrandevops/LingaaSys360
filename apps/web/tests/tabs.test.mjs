import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { URL } from 'node:url';
import { runInNewContext } from 'node:vm';
import ts from 'typescript';

const source = readFileSync(
  new URL('../src/lib/tabs.ts', import.meta.url),
  'utf8',
);
const exports = {};
runInNewContext(
  ts.transpileModule(source, {
    compilerOptions: {
      module: ts.ModuleKind.CommonJS,
      target: ts.ScriptTarget.ES2022,
    },
  }).outputText,
  { exports, require: () => ({}) },
);
const { nextTab } = exports;
const items = [
  { value: 'first' },
  { value: 'disabled', disabled: true },
  { value: 'hidden', hidden: true },
  { value: 'last' },
];

for (const [key, orientation, current, expected] of [
  ['ArrowRight', 'horizontal', 'first', 'last'],
  ['ArrowLeft', 'horizontal', 'first', 'last'],
  ['ArrowRight', 'horizontal', 'last', 'first'],
  ['ArrowLeft', 'horizontal', 'last', 'first'],
  ['ArrowDown', 'vertical', 'first', 'last'],
  ['ArrowUp', 'vertical', 'first', 'last'],
  ['Home', 'horizontal', 'last', 'first'],
  ['End', 'vertical', 'first', 'last'],
  ['ArrowUp', 'horizontal', 'first', null],
  ['ArrowRight', 'vertical', 'first', null],
  ['Enter', 'horizontal', 'first', null],
  [' ', 'horizontal', 'first', null],
]) {
  test(`${orientation} ${key} from ${current} chooses ${expected}`, () => {
    assert.equal(nextTab(items, current, key, orientation), expected);
  });
}
test('removed current tab moves to the appropriate available edge', () => {
  assert.equal(nextTab(items, 'removed', 'ArrowRight'), 'first');
  assert.equal(nextTab(items, 'removed', 'ArrowLeft'), 'last');
});
test('empty or fully unavailable lists have no navigation target', () => {
  assert.equal(nextTab([], 'missing', 'Home'), null);
  assert.equal(nextTab(items.slice(1, 3), 'disabled', 'End'), null);
});
