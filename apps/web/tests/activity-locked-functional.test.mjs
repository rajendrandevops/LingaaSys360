import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { URL } from 'node:url';
import ts from 'typescript';

const { outputText } = ts.transpileModule(
  readFileSync(
    new URL('../src/lib/activity-timeline.ts', import.meta.url),
    'utf8',
  ),
  {
    compilerOptions: {
      module: ts.ModuleKind.ES2022,
      target: ts.ScriptTarget.ES2022,
    },
  },
);
const { calculateTimeline } = await import(
  `data:text/javascript,${encodeURIComponent(outputText)}`
);

test('LOCKED is recorded time, excluded from observed work across UTC midnight', () => {
  const rows = [
    {
      id: 'locked',
      state: 'LOCKED',
      started_at: '2026-12-06T05:29:30+05:30',
      ended_at: '2026-12-06T05:30:30+05:30',
    },
  ];
  for (const day of ['2026-12-05', '2026-12-06']) {
    const value = calculateTimeline(rows, day);
    assert.equal(value.durationMs.LOCKED, 30_000);
    assert.equal(value.observedMs, 0);
  }
});

test('conflicting ACTIVE and LOCKED evidence is UNKNOWN rather than active work', () => {
  const interval = {
    started_at: '2026-12-06T10:00:00Z',
    ended_at: '2026-12-06T10:01:00Z',
  };
  const value = calculateTimeline(
    [
      { id: 'active', state: 'ACTIVE', ...interval },
      { id: 'locked', state: 'LOCKED', ...interval },
    ],
    '2026-12-06',
  );
  assert.equal(value.durationMs.UNKNOWN, 60_000);
  assert.equal(value.observedMs, 0);
  assert.equal(value.segments[0].conflict, true);
});
