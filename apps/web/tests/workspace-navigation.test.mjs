import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { URL, URLSearchParams } from 'node:url';
import { runInNewContext } from 'node:vm';
import ts from 'typescript';

function load(name, dependencies = {}) {
  const source = readFileSync(
    new URL(`../src/lib/${name}.ts`, import.meta.url),
    'utf8',
  );
  const { outputText } = ts.transpileModule(source, {
    compilerOptions: {
      module: ts.ModuleKind.CommonJS,
      target: ts.ScriptTarget.ES2022,
    },
  });
  const exports = {};
  runInNewContext(outputText, {
    exports,
    URLSearchParams,
    require: (name) => {
      assert.ok(name in dependencies, `Unexpected dependency ${name}`);
      return dependencies[name];
    },
  });
  return exports;
}
const routes = load('routes');
const { endpointWorkspaceHash, isLoopbackSearch } = load(
  'workspace-navigation',
  { './routes': routes },
);

test('assigned endpoint opens its employee and stable endpoint context', () => {
  assert.equal(
    endpointWorkspaceHash(
      {
        id: 'device-one',
        employee_id: 'employee-one',
        department_id: 'dept-one',
      },
      true,
    ),
    '#/employees/employee-one/overview?department=dept-one&device=device-one',
  );
});
test('unassigned endpoint stays in Unassigned inventory without guessing ownership', () => {
  assert.equal(
    endpointWorkspaceHash(
      { id: 'device-one', employee_id: null, department_id: null },
      true,
    ),
    '#/devices?device=device-one&status=unassigned',
  );
});
test('device-only viewers retain authorized inventory navigation', () => {
  assert.equal(
    endpointWorkspaceHash(
      {
        id: 'device-one',
        employee_id: 'employee-one',
        department_id: 'dept-one',
      },
      false,
    ),
    '#/devices?device=device-one',
  );
});
test('employee sections preserve selected endpoint and encode all identifiers', () => {
  const hash = routes.employeeDetailHash(
    'employee/one',
    'agent',
    'department & one',
    'device & one',
  );
  assert.equal(routes.employeeRoute(hash).id, 'employee/one');
  assert.equal(
    new URLSearchParams(hash.split('?')[1]).get('device'),
    'device & one',
  );
  assert.equal(
    new URLSearchParams(hash.split('?')[1]).get('department'),
    'department & one',
  );
});
test('loopback searches receive a warning, never identity resolution', () => {
  for (const value of ['127.0.0.1', '127.2.3.4', '::1', '[::1]', ' localhost '])
    assert.equal(isLoopbackSearch(value), true);
  for (const value of ['192.0.2.87', 'employee-one'])
    assert.equal(isLoopbackSearch(value), false);
});
test('new history and productivity deep links preserve permission boundaries', () => {
  const user = { is_super_admin: false, permissions: ['employees:view'] };
  assert.equal(
    routes.canRestoreAuthorizedRoute(
      '#/employees/one/history',
      user,
      () => true,
    ),
    false,
  );
  assert.equal(
    routes.canRestoreAuthorizedRoute(
      '#/employees/one/productivity',
      user,
      () => true,
    ),
    false,
  );
  user.permissions.push('devices:view', 'productivity:view');
  assert.equal(
    routes.canRestoreAuthorizedRoute(
      '#/employees/one/history',
      user,
      () => true,
    ),
    true,
  );
  assert.equal(
    routes.canRestoreAuthorizedRoute(
      '#/employees/one/productivity',
      user,
      () => true,
    ),
    true,
  );
});
