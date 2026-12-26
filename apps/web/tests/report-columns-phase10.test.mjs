import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { URL } from 'node:url';
import test from 'node:test';
import { runInNewContext } from 'node:vm';
import ts from 'typescript';

const exports = {};
runInNewContext(
  ts.transpileModule(
    readFileSync(
      new URL('../src/lib/report-columns.ts', import.meta.url),
      'utf8',
    ),
    { compilerOptions: { module: ts.ModuleKind.CommonJS } },
  ).outputText,
  { exports },
);
const order = (columns, kind) =>
  Array.from(exports.prioritizeReportColumns(columns, kind));

test('inventory keeps readable identity and heartbeat before technical fields', () => {
  const source = [
    'id',
    'hostname',
    'device_uid',
    'agent_version',
    'connection_status',
    'last_seen_at',
    'employee_id',
    'department_id',
  ];
  const saved = [...source];
  const result = order(source, 'inventory');
  assert.deepEqual(result.slice(0, 3), [
    'hostname',
    'connection_status',
    'last_seen_at',
  ]);
  assert.deepEqual([...result].sort(), [...source].sort());
  assert.deepEqual(source, saved);
});
test('assignment and alert projections retain every server field', () => {
  for (const [kind, source, first] of [
    [
      'assignments',
      [
        'id',
        'device_id',
        'employee_id',
        'department_id',
        'assigned_at',
        'unassigned_at',
      ],
      'employee_id',
    ],
    [
      'alerts',
      [
        'id',
        'rule_name',
        'event_summary',
        'severity',
        'status',
        'device_id',
        'department_id',
        'occurred_at',
      ],
      'rule_name',
    ],
  ]) {
    const result = order(source, kind);
    assert.equal(result[0], first);
    assert.deepEqual([...result].sort(), [...source].sort());
  }
});
test('unknown columns and datasets preserve original relative order', () => {
  assert.deepEqual(order(['extra_b', 'hostname', 'extra_a'], 'inventory'), [
    'hostname',
    'extra_b',
    'extra_a',
  ]);
  assert.deepEqual(order(['b', 'a', 'a'], 'future'), ['b', 'a', 'a']);
});
