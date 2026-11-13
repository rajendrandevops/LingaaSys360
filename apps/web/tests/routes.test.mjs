import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { URL, URLSearchParams } from 'node:url';
import { runInNewContext } from 'node:vm';
import ts from 'typescript';

const source = readFileSync(
  new URL('../src/lib/routes.ts', import.meta.url),
  'utf8',
);
const { outputText } = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.ES2022 },
});
const {
  decodeRouteSegment,
  employeeRoute,
  employeeDetailHash,
  canonicalDepartmentHash,
  employeeModuleHash,
  primaryNavPage,
  canRestoreAuthorizedRoute,
  accountSection,
} = await import(`data:text/javascript,${encodeURIComponent(outputText)}`);

test('valid employee identifiers and tab segments remain usable', () => {
  assert.equal(
    decodeRouteSegment('123e4567-e89b-12d3-a456-426614174000'),
    '123e4567-e89b-12d3-a456-426614174000',
  );
  assert.equal(decodeRouteSegment('apps%2Durls'), 'apps-urls');
});

test('legacy department Settings URL redirects to Overview with department context', () => {
  const old =
    '#/departments?department=tech-infra&section=settings&view=compact';
  assert.equal(
    canonicalDepartmentHash(old),
    '#/departments?department=tech-infra&section=overview&view=compact',
  );
  assert.equal(
    canonicalDepartmentHash(
      '#/departments?department=tech-infra&section=employees',
    ),
    '#/departments?department=tech-infra&section=employees',
  );
  assert.equal(
    canonicalDepartmentHash('#/settings?section=security'),
    '#/settings?section=security',
  );
});

test('employee links preserve identity and department through refresh and history', () => {
  const id = '123e4567-e89b-12d3-a456-426614174000';
  const profile = employeeDetailHash(id, null, 'tech-infra');
  const activity = employeeDetailHash(id, 'activity', 'tech-infra');
  const devices = employeeDetailHash(id, 'devices', 'tech-infra');
  assert.equal(activity, `#/employees/${id}/activity?department=tech-infra`);
  assert.equal(profile, `#/employees/${id}?department=tech-infra`);
  assert.deepEqual(employeeRoute(profile), {
    id,
    tab: undefined,
    department: 'tech-infra',
  });
  assert.deepEqual(employeeRoute(activity), {
    id,
    tab: 'activity',
    department: 'tech-infra',
  });
  assert.deepEqual(employeeRoute(devices), {
    id,
    tab: 'devices',
    department: 'tech-infra',
  });
  assert.deepEqual(employeeRoute(activity), {
    id,
    tab: 'activity',
    department: 'tech-infra',
  });
  assert.equal(employeeRoute(`#/employees?employee=${id}`).id, id);
  assert.deepEqual(employeeRoute(employeeDetailHash(id, null)), {
    id,
    tab: undefined,
    department: null,
  });
  assert.equal(employeeRoute('#/employees/%GG/activity').id, null);
});

test('old department employee preview links redirect to the existing profile', () => {
  const old =
    '#/departments?department=tech-infra&section=employees&employee=employee-one';
  assert.equal(
    canonicalDepartmentHash(old),
    '#/employees/employee-one?department=tech-infra',
  );
});

test('employee tabs keep global Employees active; global workspaces carry employee and device identity', () => {
  const id = '123e4567-e89b-12d3-a456-426614174000';
  const device = '723e4567-e89b-12d3-a456-426614174000';
  const profile = employeeDetailHash(id, 'devices', 'tech-infra');
  assert.equal(primaryNavPage(profile), 'employees');
  const global = employeeModuleHash('devices', id, device);
  assert.equal(primaryNavPage(global), 'devices');
  assert.deepEqual(
    Object.fromEntries(new URLSearchParams(global.split('?')[1])),
    { employee: id, device },
  );
  assert.equal(primaryNavPage(employeeModuleHash('activity', id)), 'activity');
});

test('absent and malformed segments cannot crash navigation', () => {
  for (const value of [undefined, '', '%', '%GG', '%E0%A4%A', '%FF']) {
    assert.equal(decodeRouteSegment(value), null);
  }
});

test('login return routes preserve local deep links and reject external targets', async () => {
  const { outputText: common } = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS },
  });
  const values = new Map();
  const exports = {};
  runInNewContext(common, {
    exports,
    window: {
      sessionStorage: {
        setItem: (k, v) => values.set(k, v),
        getItem: (k) => values.get(k),
        removeItem: (k) => values.delete(k),
      },
    },
  });
  exports.rememberRoute('#/settings?section=security');
  assert.equal(exports.restoredRoute(), '#/settings?section=security');
  assert.equal(values.size, 0);
  for (const route of [
    'https://evil.invalid',
    '//evil.invalid',
    '#/login',
    '#/verify',
    '#//evil.invalid',
  ]) {
    values.set('lingaasys-return-route', route);
    assert.equal(exports.restoredRoute(), '#/dashboard');
  }
});

test('manual logout clears saved route so next login opens Dashboard', () => {
  const { outputText: common } = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS },
  });
  const values = new Map();
  const exports = {};
  runInNewContext(common, {
    exports,
    window: {
      sessionStorage: {
        setItem: (key, value) => values.set(key, value),
        getItem: (key) => values.get(key),
        removeItem: (key) => values.delete(key),
      },
    },
  });
  exports.rememberRoute('#/screenshots');
  exports.clearReturnRoute();
  assert.equal(values.has('lingaasys-return-route'), false);
  assert.equal(exports.restoredRoute(), '#/dashboard');
});

test('expired sessions restore only a locally valid route authorized for the new user', () => {
  const user = { is_super_admin: false, permissions: ['employees:view'] };
  const allowed = (page) => page === 'employees' || page === 'dashboard';
  assert.equal(
    canRestoreAuthorizedRoute('#/employees/id', user, allowed),
    true,
  );
  assert.equal(
    canRestoreAuthorizedRoute('#/employees/id/screenshots', user, allowed),
    false,
  );
  assert.equal(
    canRestoreAuthorizedRoute('#/screenshots', user, allowed),
    false,
  );
  assert.equal(canRestoreAuthorizedRoute('#/unknown', user, allowed), false);
  assert.equal(
    canRestoreAuthorizedRoute('#/employees/id/unknown', user, allowed),
    false,
  );
  assert.equal(
    canRestoreAuthorizedRoute('#/employees/id/usb-events', user, allowed),
    false,
  );
  assert.equal(
    canRestoreAuthorizedRoute(
      '#/employees/id/activity',
      { ...user, permissions: ['employees:view', 'activity:view'] },
      allowed,
    ),
    true,
  );
  const { outputText: common } = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS },
  });
  const values = new Map([['lingaasys-return-route', '#/screenshots']]);
  const exports = {};
  runInNewContext(common, {
    exports,
    window: {
      sessionStorage: {
        getItem: (key) => values.get(key),
        removeItem: (key) => values.delete(key),
      },
    },
  });
  assert.equal(
    exports.restoredRoute((route) =>
      exports.canRestoreAuthorizedRoute(route, user, allowed),
    ),
    '#/dashboard',
  );
  assert.equal(values.size, 0);
});

test('account section routes remain distinct through refresh and direct links', () => {
  assert.equal(accountSection('#/account'), 'profile');
  assert.equal(accountSection('#/account?section=password'), 'password');
  assert.equal(accountSection('#/account?section=security'), 'security');
  assert.equal(accountSection('#/account?section=unknown'), 'profile');
});

test('only fresh explicit navigation intent can override Dashboard after login', () => {
  const common = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS },
  }).outputText;
  const values = new Map();
  const exports = {};
  let now = 1000000;
  runInNewContext(common, {
    exports,
    Date: { now: () => now },
    window: {
      sessionStorage: {
        getItem: (key) => values.get(key),
        setItem: (key, value) => values.set(key, value),
        removeItem: (key) => values.delete(key),
      },
    },
  });
  values.set('lingaasys-return-route', '#/reports');
  assert.equal(exports.restoredRoute(), '#/dashboard');
  exports.rememberRoute('#/reports', 'deep-link');
  assert.equal(
    exports.restoredRoute(() => true),
    '#/reports',
  );
  assert.equal(exports.restoredRoute(), '#/dashboard');
  exports.rememberRoute('#/devices', 'expired');
  assert.equal(
    exports.restoredRoute(() => false),
    '#/dashboard',
  );
  exports.rememberRoute('#/devices', 'expired');
  now += 16 * 60 * 1000;
  assert.equal(exports.restoredRoute(), '#/dashboard');
  exports.rememberRoute('#/reports', 'expired');
  exports.clearReturnRoute();
  assert.equal(exports.restoredRoute(), '#/dashboard');
  values.set('lingaasys-return-intent', 'broken-json');
  assert.equal(exports.restoredRoute(), '#/dashboard');
});

test('independent employees and department counts hydrate from persisted API records', async () => {
  const source = readFileSync(
    new URL('../src/data/operational.ts', import.meta.url),
    'utf8',
  );
  const { outputText } = ts.transpileModule(source, {
    compilerOptions: {
      module: ts.ModuleKind.CommonJS,
      target: ts.ScriptTarget.ES2022,
    },
  });
  const exports = {};
  const employee = {
    id: 'synthetic-employee',
    employee_code: 'TI-001',
    display_name: 'Fixture Employee',
    department_id: 'synthetic-department',
    department_name: 'Tech Infra',
    device_ids: [],
  };
  runInNewContext(outputText, {
    exports,
    require: () => ({
      api: {
        departments: async () => [
          {
            id: 'synthetic-department',
            name: 'Tech Infra',
            description: '',
            manager_name: 'Santhosh',
            status: 'active',
            employee_count: 1,
          },
        ],
        devices: async () => [],
        employees: async () => [employee],
      },
    }),
  });
  await exports.hydrateOperationalData([], true);
  assert.equal(exports.getOperationalDepartments()[0].employeeCount, 1);
  assert.equal(
    exports.getOperationalEmployees()[0].departmentId,
    'synthetic-department',
  );
  assert.equal(exports.getOperationalEmployees()[0].devices.length, 0);
  exports.clearOperationalData();
  assert.equal(exports.getOperationalEmployees().length, 0);
});
