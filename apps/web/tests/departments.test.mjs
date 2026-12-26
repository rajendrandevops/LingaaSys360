import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import test from 'node:test';
import { URL, URLSearchParams } from 'node:url';
import { runInNewContext } from 'node:vm';
import ts from 'typescript';

const localRequire = createRequire(import.meta.url);
const retryExports = {};
runInNewContext(
  ts.transpileModule(
    readFileSync(
      new URL('../src/components/DirectoryRetryButton.tsx', import.meta.url),
      'utf8',
    ),
    {
      compilerOptions: {
        module: ts.ModuleKind.CommonJS,
        jsx: ts.JsxEmit.ReactJSX,
      },
    },
  ).outputText,
  { exports: retryExports, require: localRequire },
);
const source = readFileSync(
  new URL('../src/components/Departments.tsx', import.meta.url),
  'utf8',
);
const { outputText } = ts.transpileModule(source, {
  compilerOptions: {
    module: ts.ModuleKind.CommonJS,
    target: ts.ScriptTarget.ES2022,
    jsx: ts.JsxEmit.ReactJSX,
  },
});
const routeSource = readFileSync(
  new URL('../src/lib/routes.ts', import.meta.url),
  'utf8',
);
const routeExports = {};
runInNewContext(
  ts.transpileModule(routeSource, {
    compilerOptions: { module: ts.ModuleKind.CommonJS },
  }).outputText,
  { exports: routeExports, URLSearchParams },
);
const directorySource = readFileSync(
  new URL(
    '../src/components/department-employee-directory.ts',
    import.meta.url,
  ),
  'utf8',
);
const directoryExports = {};
runInNewContext(
  ts.transpileModule(directorySource, {
    compilerOptions: { module: ts.ModuleKind.CommonJS },
  }).outputText,
  { exports: directoryExports },
);
const department = {
  id: 'tech-infra',
  name: 'Tech Infra',
  code: 'TECH',
  description: '',
  manager: 'Santhosh',
  status: 'Active',
  employeeCount: 1,
};
const employee = {
  id: 'employee-one',
  employeeCode: 'TEST-001',
  name: 'Test Employee 01',
  displayName: 'Test Employee 01',
  ecNumber: 'EC-001',
  category: 'L1',
  departmentId: 'tech-infra',
  devices: [],
};

function render(
  section,
  {
    records = [department],
    employees = [employee],
    hash,
    can = () => true,
  } = {},
) {
  const exports = {};
  let stateIndex = 0;
  const scopedEmployees = employees.filter(
    (item) => item.departmentId === 'tech-infra',
  );
  const selected = records.find((item) => item.id === 'tech-infra');
  const loadedStates = {
    1: records,
    2: selected ? { ...selected, employeeCount: scopedEmployees.length } : null,
    3: {
      items: scopedEmployees.slice(0, 12).map((item) => ({
        id: item.id,
        employee_code: item.employeeCode,
        display_name: item.displayName || item.name,
        category: item.category,
        department_id: item.departmentId,
        device_ids: [],
        device_hostnames: [],
      })),
      total: scopedEmployees.length,
      page: 1,
      page_size: 12,
    },
    4: { items: [], total: 0, page: 1, page_size: 20 },
    5: [...new Set(scopedEmployees.map((item) => item.category))],
  };
  runInNewContext(outputText, {
    exports,
    window: {
      location: {
        hash: hash ?? `#/departments?department=tech-infra&section=${section}`,
      },
    },
    URLSearchParams,
    require: (name) => {
      if (name.endsWith('.css')) return {};
      if (name === '../lib/tabs')
        return {
          useTabs: (selected) => ({
            listProps: { role: 'tablist' },
            getTabProps: (value) => ({
              role: 'tab',
              'aria-selected': selected === value,
            }),
            panelProps: { role: 'tabpanel' },
          }),
        };

      if (name === '../data/operational')
        return {
          getOperationalDepartments: () => records,
          getOperationalEmployees: () => employees,
          getManagedDevices: () => [],
          setOperationalDepartments: () => {},
          mapApiDepartment: (value) => value,
          mapApiDevice: (value) => value,
        };
      if (name === '../lib/api/client')
        return { api: {}, apiErrorMessage: () => 'Unavailable' };
      if (name === '../lib/routes') return routeExports;
      if (name === './department-employee-directory') return directoryExports;
      if (name === './Toast') return { useToast: () => () => {} };
      if (name === './DirectoryRetryButton') return retryExports;
      if (name === './SearchInput')
        return { default: ({ label }) => createElement('label', null, label) };
      if (name === './ui')
        return { Icon: () => createElement('span', null, 'icon') };
      if (name === 'react')
        return {
          ...localRequire(name),
          useState(initial) {
            const slot = ++stateIndex;
            return localRequire(name).useState(
              slot in loadedStates ? loadedStates[slot] : initial,
            );
          },
        };
      if (name === 'react/jsx-runtime') return localRequire(name);
      throw new Error(`Unexpected import: ${name}`);
    },
  });
  return renderToStaticMarkup(
    createElement(exports.default, { headingRef: null, can }),
  );
}

test('department workspace has three tabs and one edit action in its header', () => {
  const html = render('overview');
  assert.equal((html.match(/role="tab"/g) ?? []).length, 3);
  assert.match(html, /Overview/);
  assert.match(html, /Employees/);
  assert.match(html, /Devices/);
  assert.doesNotMatch(
    html,
    /Department settings|Edit department details|>Settings</,
  );
  assert.equal((html.match(/>Edit</g) ?? []).length, 1);
  assert.match(html, />Disable</);
  assert.match(html, />Delete</);
  assert.doesNotMatch(html, /Add Department/);
});

test('empty directory offers one Add Department action', () => {
  const html = render('overview', {
    records: [],
    employees: [],
    hash: '#/departments',
  });
  assert.equal((html.match(/Add Department/g) ?? []).length, 1);
});

test('department actions remain disabled without matching role permissions', () => {
  const html = render('overview', { can: () => false });
  assert.match(html, /<button[^>]*disabled=""[^>]*>Edit<\/button>/);
  assert.match(html, /<button[^>]*disabled=""[^>]*>Disable<\/button>/);
  assert.match(html, /<button[^>]*disabled=""[^>]*>Delete<\/button>/);
});

test('Tech Infra employee card opens full details without an assigned device', () => {
  const html = render('employees');
  assert.match(html, /Test Employee 01/);
  assert.match(html, /TEST-001/);
  assert.doesNotMatch(html, /EC-001|EC number/);
  assert.match(html, /L1/);
  assert.match(html, /No device/);
  assert.match(
    html,
    /href="#\/employees\/employee-one\?department=tech-infra"/,
  );
  assert.match(html, /Search department employees/);
  assert.doesNotMatch(html, /org-dept__employee-preview/);
  assert.doesNotMatch(html, /Offline/);
});

test('old department employee preview URL is not rendered as a second profile', () => {
  const html = render('employees', {
    hash: '#/departments?department=tech-infra&section=employees&employee=employee-one',
  });
  assert.match(
    html,
    /href="#\/employees\/employee-one\?department=tech-infra"/,
  );
  assert.doesNotMatch(html, /Open Employee 360|org-dept__employee-preview/);
});

test('employee from another department is never shown in this department list', () => {
  const html = render('employees', {
    employees: [{ ...employee, id: 'other', departmentId: 'elsewhere' }],
  });
  assert.match(html, /No employees are assigned to this department/);
  assert.doesNotMatch(html, /href="#\/employees\/other/);
});

test('device details are not inferred when the role cannot view devices', () => {
  const html = render('employees', {
    can: (permission) => permission !== 'devices:view',
  });
  assert.match(html, /Device details restricted/);
  assert.doesNotMatch(html, /No device assigned|With a device/);
});

test('old Settings bookmark renders Overview and Devices has a clear empty state', () => {
  assert.match(render('settings'), /<h2>Overview<\/h2>/);
  assert.match(render('devices'), /No devices are assigned to this department/);
});

test('directory filters by search, category, and real device assignment', () => {
  const assigned = {
    ...employee,
    id: 'employee-two',
    employeeCode: 'TEST-002',
    name: 'Second Employee',
    ecNumber: 'EC-002',
    category: 'L2',
    devices: [{ id: 'device-one', connectionStatus: 'Stale' }],
  };
  const records = [employee, assigned];
  const filter = directoryExports.filterDepartmentEmployees;
  assert.deepEqual(
    Array.from(filter(records, 'test-001', 'all', 'all'), (item) => item.id),
    ['employee-one'],
  );
  assert.equal(filter(records, 'ec-001', 'all', 'all').length, 0);
  assert.deepEqual(
    Array.from(filter(records, 'second', 'L2', 'assigned'), (item) => item.id),
    ['employee-two'],
  );
  assert.deepEqual(
    Array.from(filter(records, '', 'all', 'unassigned'), (item) => item.id),
    ['employee-one'],
  );
  assert.equal(filter(records, '', 'L1', 'assigned').length, 0);
});

test('large employee directory renders only one bounded page with navigation', () => {
  const employees = Array.from({ length: 27 }, (_, index) => ({
    ...employee,
    id: `employee-${index + 1}`,
    employeeCode: `TEST-${String(index + 1).padStart(3, '0')}`,
    name: `Employee ${index + 1}`,
  }));
  const html = render('employees', { employees });
  assert.equal(
    (html.match(/class="org-dept__employee-card"/g) ?? []).length,
    12,
  );
  assert.match(html, /Showing 1–12 of 27 employees/);
  assert.match(html, /Page 1 of 3/);
  assert.doesNotMatch(html, /employee-13\?department=tech-infra/);
  const lastPage = directoryExports.employeePage(employees, 3);
  assert.equal(lastPage.items.length, 3);
  assert.equal(lastPage.page, 3);
});
