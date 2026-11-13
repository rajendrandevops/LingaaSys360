import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { URL } from 'node:url';
import ts from 'typescript';

const source = readFileSync(
  new URL('../src/lib/device-dashboard.ts', import.meta.url),
  'utf8',
);
const { outputText } = ts.transpileModule(source, {
  compilerOptions: {
    module: ts.ModuleKind.ES2022,
    target: ts.ScriptTarget.ES2022,
  },
});
const { countDeviceViews, deviceMatchesView, deviceViews, dashboardViews } =
  await import(`data:text/javascript,${encodeURIComponent(outputText)}`);

const device = (assignment, connectionStatus, extra = {}) => ({
  assignment,
  connectionStatus,
  enrollmentStatus: 'Assigned',
  agentHealth: 'healthy',
  inventoryStatus: 'current',
  lastSeen:
    connectionStatus === 'Never connected' ? '' : '13/10/2026, 03:01 PM IST',
  ...extra,
});

test('assignment and server connectivity categories classify independently', () => {
  assert.deepEqual(dashboardViews, [
    'All Devices',
    'Assigned',
    'Online',
    'Offline',
  ]);
  const devices = [
    device({ employeeId: 'one' }, 'Online'),
    device(null, 'Offline'),
    device({ employeeId: 'two' }, 'Stale'),
    device(null, 'Never connected'),
  ];
  const counts = countDeviceViews(devices);
  assert.deepEqual(
    deviceViews.map((view) => counts[view]),
    [4, 2, 2, 1, 3, 1, 1, 0],
  );
  assert.equal(deviceMatchesView(devices[3], 'Never Connected'), true);
  assert.equal(deviceMatchesView(devices[3], 'Offline'), true);
  assert.equal(countDeviceViews([])['All Devices'], 0);
  assert.equal(deviceMatchesView(device(null, 'Unknown'), 'Offline'), true);
  assert.equal(counts.Online + counts.Offline, counts['All Devices']);
});

test('attention may overlap assignment and connectivity and needs no heartbeat calculation', () => {
  const devices = [
    device({ employeeId: 'one' }, 'Online', { agentHealth: 'degraded' }),
    device(null, 'Offline', { enrollmentStatus: 'Needs Attention' }),
    device(null, 'Never connected', { inventoryStatus: 'error' }),
    device(null, 'Stale', { agentHealth: 'unknown' }),
  ];
  const counts = countDeviceViews(devices);
  assert.equal(counts['Needs Attention'], 3);
  assert.equal(counts.Assigned, 1);
  assert.equal(counts.Unassigned, 3);
  assert.equal(counts['Never Connected'], 1);
  assert.equal(deviceMatchesView(devices[3], 'Needs Attention'), false);
});

test('view and existing department/employee filters can be combined', () => {
  const devices = [
    device({ employeeId: 'one', departmentId: 'tech' }, 'Online'),
    device({ employeeId: 'two', departmentId: 'sales' }, 'Online'),
    device(null, 'Online'),
  ];
  const filtered = devices.filter(
    (record) =>
      record.assignment?.departmentId === 'tech' &&
      record.assignment?.employeeId === 'one' &&
      deviceMatchesView(record, 'Online'),
  );
  assert.equal(filtered.length, 1);
});
