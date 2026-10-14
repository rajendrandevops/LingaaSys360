import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { URL } from 'node:url';
import ts from 'typescript';

const source = readFileSync(
  new URL('../src/lib/activity-timeline.ts', import.meta.url),
  'utf8',
);
const { outputText } = ts.transpileModule(source, {
  compilerOptions: {
    module: ts.ModuleKind.ES2022,
    target: ts.ScriptTarget.ES2022,
  },
});
const { calculateTimeline, sampleActivity } = await import(
  `data:text/javascript,${encodeURIComponent(outputText)}`
);
const minute = 60_000;
const row = (state, started_at, ended_at, id = 'fixture') => ({
  id,
  state,
  started_at,
  ended_at,
});

test('sample preview is deterministic, employee bound, and totals explicit states only', () => {
  const sample = sampleActivity('employee-one', '2026-01-15');
  assert.equal(sample.employee_id, 'employee-one');
  assert.equal(sample.collection_status, 'not_implemented');
  assert.deepEqual(sample, sampleActivity('employee-one', '2026-01-15'));
  const timeline = calculateTimeline(sample.intervals, sample.date);
  assert.equal(timeline.durationMs.ACTIVE, 160 * minute);
  assert.equal(timeline.durationMs.IDLE, 10 * minute);
  assert.equal(timeline.durationMs.BREAK, 20 * minute);
  assert.equal(timeline.durationMs.OFFLINE, 30 * minute);
  assert.equal(timeline.observedMs, 190 * minute);
  assert.equal(timeline.last - timeline.first, 220 * minute);
});

test('no observations and gaps are never treated as idle or breaks', () => {
  assert.equal(calculateTimeline([], '2026-01-15').observedMs, 0);
  const timeline = calculateTimeline(
    [
      row('ACTIVE', '2026-01-15T10:00:00Z', '2026-01-15T10:05:00Z'),
      row('ACTIVE', '2026-01-15T10:10:00Z', '2026-01-15T10:15:00Z'),
    ],
    '2026-01-15',
  );
  assert.equal(timeline.durationMs.UNKNOWN, 5 * minute);
  assert.equal(timeline.durationMs.IDLE, 0);
  assert.equal(timeline.durationMs.BREAK, 0);
  assert.equal(timeline.observedMs, 10 * minute);
});

test('duplicate intervals count once and conflicting overlaps become UNKNOWN', () => {
  const timeline = calculateTimeline(
    [
      row('ACTIVE', '2026-01-15T09:00:00Z', '2026-01-15T10:00:00Z', 'one'),
      row(
        'ACTIVE',
        '2026-01-15T09:00:00Z',
        '2026-01-15T10:00:00Z',
        'duplicate',
      ),
      row('IDLE', '2026-01-15T09:30:00Z', '2026-01-15T10:30:00Z', 'conflict'),
    ],
    '2026-01-15',
  );
  assert.equal(timeline.durationMs.ACTIVE, 30 * minute);
  assert.equal(timeline.durationMs.UNKNOWN, 30 * minute);
  assert.equal(timeline.durationMs.IDLE, 30 * minute);
  assert.equal(timeline.segments[1].conflict, true);
  assert.equal(timeline.observedMs, 60 * minute);
});

test('UTC day clipping and offset timestamps preserve real instants at midnight', () => {
  const interval = row(
    'ACTIVE',
    '2026-01-15T23:50:00Z',
    '2026-01-16T00:10:00Z',
  );
  assert.equal(
    calculateTimeline([interval], '2026-01-15').observedMs,
    10 * minute,
  );
  assert.equal(
    calculateTimeline([interval], '2026-01-16').observedMs,
    10 * minute,
  );
  const offset = row(
    'ACTIVE',
    '2026-01-16T05:20:00+05:30',
    '2026-01-16T05:40:00+05:30',
  );
  assert.equal(
    calculateTimeline([offset], '2026-01-15').observedMs,
    10 * minute,
  );
  assert.equal(
    calculateTimeline([offset], '2026-01-16').observedMs,
    10 * minute,
  );
});

test('invalid timestamps and impossible dates cannot create observed time', () => {
  const timeline = calculateTimeline(
    [
      row('ACTIVE', 'invalid', '2026-01-15T10:00:00Z'),
      row('ACTIVE', '2026-01-15T09:00:00', '2026-01-15T10:00:00'),
      row('BREAK', '2026-01-15T10:00:00Z', '2026-01-15T09:00:00Z'),
    ],
    '2026-01-15',
  );
  assert.equal(timeline.observedMs, 0);
  assert.throws(() => calculateTimeline([], '2026-02-30'), /Invalid UTC date/);
});
