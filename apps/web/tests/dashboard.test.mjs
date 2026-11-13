import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { URL } from 'node:url';
import ts from 'typescript';

const source = readFileSync(
  new URL('../src/lib/dashboard-summary.ts', import.meta.url),
  'utf8',
);
const { outputText } = ts.transpileModule(source, {
  compilerOptions: {
    module: ts.ModuleKind.ES2022,
    target: ts.ScriptTarget.ES2022,
  },
});
const { validateDashboardSummary, dashboardRangeError, dashboardDeviceShare } =
  await import(`data:text/javascript,${encodeURIComponent(outputText)}`);

const summary = () => ({
  managed_devices: 10,
  online_devices: 4,
  offline_devices: 6,
  stale_devices: 2,
  never_connected_devices: 1,
  assigned_devices: 7,
  unassigned_devices: 3,
  employees: 12,
  departments: 3,
  open_alerts: 0,
  usage_observations: 0,
  telemetry_available: false,
  agent_collection: 'not_implemented',
  as_of: '2026-11-10T10:00:00Z',
});

test('preserves scoped counts and offline subsets without inventing unknown telemetry', () => {
  const value = summary();
  assert.equal(validateDashboardSummary(value), value);
  assert.equal('unknown_devices' in value, false);
  assert.equal('agent_health' in value, false);
  assert.equal(
    dashboardDeviceShare(value.offline_devices, value.managed_devices),
    '60% of managed devices',
  );
});

test('accepts a genuinely empty scope and gives no-device percentages a clear label', () => {
  const value = summary();
  for (const key of Object.keys(value))
    if (typeof value[key] === 'number') value[key] = 0;
  assert.equal(validateDashboardSummary(value).managed_devices, 0);
  assert.equal(dashboardDeviceShare(0, 0), 'No managed devices');
});

for (const field of Object.keys(summary())) {
  test(`rejects missing ${field} rather than rendering a zero or Restricted count`, () => {
    const value = summary();
    delete value[field];
    assert.throws(
      () => validateDashboardSummary(value),
      /incomplete or inconsistent/,
    );
  });
}

for (const [field, invalid] of [
  ['online_devices', -1],
  ['employees', '12'],
  ['departments', 0.5],
  ['open_alerts', NaN],
  ['open_alerts', Number.MAX_SAFE_INTEGER + 1],
  ['managed_devices', 11],
  ['assigned_devices', 9],
  ['stale_devices', 6],
  ['as_of', 'invalid'],
  ['telemetry_available', 1],
  ['agent_collection', 'available'],
]) {
  test(`rejects invalid or inconsistent ${field}: ${invalid}`, () => {
    assert.throws(() =>
      validateDashboardSummary({ ...summary(), [field]: invalid }),
    );
  });
}

test('does not equate stored observations with implemented live collection', () => {
  const value = validateDashboardSummary({
    ...summary(),
    usage_observations: 3,
    telemetry_available: true,
  });
  assert.equal(value.agent_collection, 'not_implemented');
  assert.equal(value.usage_observations, 3);
});

test('accepts open-ended and same-day UTC ranges and the 366-day boundary', () => {
  for (const [from, through] of [
    ['', ''],
    ['2026-01-01', ''],
    ['', '2026-01-01'],
    ['2026-01-01', '2026-01-01'],
    ['2024-01-01', '2025-01-01'],
  ])
    assert.equal(dashboardRangeError(from, through), null);
});

test('rejects reversed, oversized and unsupported server date ranges before a request', () => {
  assert.match(dashboardRangeError('2026-01-02', '2026-01-01'), /on or after/);
  assert.match(dashboardRangeError('2024-01-01', '2025-01-02'), /366 days/);
  assert.match(dashboardRangeError('', '9999-12-31'), /before/);
});
