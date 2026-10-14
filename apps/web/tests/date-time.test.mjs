import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { URL } from 'node:url';
import ts from 'typescript';

const source = readFileSync(
  new URL('../src/lib/date-time.ts', import.meta.url),
  'utf8',
);
const { outputText } = ts.transpileModule(source, {
  compilerOptions: {
    module: ts.ModuleKind.ES2022,
    target: ts.ScriptTarget.ES2022,
  },
});
const { formatDateOnly, formatIstTimestamp } = await import(
  `data:text/javascript,${encodeURIComponent(outputText)}`
);

test('UTC timestamps convert across IST midnight independent of browser timezone', () => {
  assert.equal(
    formatIstTimestamp('2026-10-13T18:29:00Z'),
    '13/10/2026, 11:59 PM IST',
  );
  assert.equal(
    formatIstTimestamp('2026-10-13T18:30:00Z'),
    '14/10/2026, 12:00 AM IST',
  );
  assert.equal(
    formatIstTimestamp('2026-10-13T09:31:00Z'),
    '13/10/2026, 03:01 PM IST',
  );
  assert.equal(
    formatIstTimestamp('2026-10-13T15:01:00+05:30'),
    '13/10/2026, 03:01 PM IST',
  );
});

test('date-only values retain their day and invalid or ambiguous values are rejected', () => {
  assert.equal(formatDateOnly('2026-10-13'), '13/10/2026');
  assert.equal(formatDateOnly('2026-02-30'), '—');
  assert.equal(formatDateOnly(''), '—');
  assert.equal(formatIstTimestamp('2026-10-13'), '—');
  assert.equal(formatIstTimestamp('2026-10-13T12:00:00'), '—');
  assert.equal(formatIstTimestamp('invalid'), '—');
  assert.equal(formatIstTimestamp(null), '—');
});
