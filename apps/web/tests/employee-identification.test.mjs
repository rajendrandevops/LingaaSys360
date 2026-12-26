import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import test from 'node:test';
import { setImmediate } from 'node:timers/promises';
import { URL, URLSearchParams } from 'node:url';
import { runInNewContext } from 'node:vm';
import ts from 'typescript';

const requireLocal = createRequire(import.meta.url);
function load(relative, mocks = {}) {
  const source = readFileSync(new URL(relative, import.meta.url), 'utf8');
  const { outputText } = ts.transpileModule(source, {
    compilerOptions: {
      module: ts.ModuleKind.CommonJS,
      target: ts.ScriptTarget.ES2022,
      jsx: ts.JsxEmit.ReactJSX,
    },
  });
  const exports = {};
  runInNewContext(outputText, {
    exports,
    require: (name) =>
      mocks[name] ??
      (name === '../lib/date-time' ? dateTime : requireLocal(name)),
  });
  return exports;
}
const dateTime = load('../src/lib/date-time.ts');
const retryButton = load('../src/components/DirectoryRetryButton.tsx');

test('one employee PATCH refreshes names and department counts without changing device identity', async () => {
  let calls = 0;
  const original = {
    id: 'employee',
    employee_code: 'E-01',
    display_name: 'Before',
    ec_number: 'EC-01',
    department_id: 'north',
    category: 'Employee',
    status: 'active',
  };
  const data = load('../src/data/operational.ts', {
    '../lib/api/client': {
      api: {
        updateEmployee: async (id, payload) => {
          calls += 1;
          assert.equal(id, original.id);
          return { ...original, ...payload };
        },
      },
    },
  });
  data.setOperationalDepartments([
    { id: 'north', employeeCount: 1 },
    { id: 'south', employeeCount: 0 },
  ]);
  data.setOperationalEmployees([original]);
  data.setManagedDevices([
    {
      id: 'device',
      deviceUid: 'unchanged-agent',
      assignment: {
        employeeId: 'employee',
        departmentId: 'north',
        employeeCode: 'E-01',
        displayName: 'Before',
      },
    },
  ]);
  await data.updateOperationalEmployee('employee', { display_name: 'After' });
  assert.equal(calls, 1);
  assert.equal(data.getManagedDevices()[0].assignment.displayName, 'After');
  assert.equal(data.getManagedDevices()[0].deviceUid, 'unchanged-agent');
  assert.equal(data.getOperationalDepartments()[0].employeeCount, 1);
  data.setManagedDevices([]);
  await data.updateOperationalEmployee('employee', { department_id: 'south' });
  assert.equal(data.getOperationalDepartments()[0].employeeCount, 0);
  assert.equal(data.getOperationalDepartments()[1].employeeCount, 1);
});

test('nameless employee keeps UUID assignment, EC number and category in UI data', () => {
  const data = load('../src/data/operational.ts', {
    '../lib/api/client': { api: {} },
  });
  const employeeId = '123e4567-e89b-12d3-a456-426614174000';
  data.setOperationalEmployees([
    {
      id: employeeId,
      employee_code: '70192',
      display_name: null,
      ec_number: 'EC-70192',
      category: 'L2',
      department_id: 'team-1',
      device_ids: [],
    },
  ]);
  data.setManagedDevices([
    data.mapApiDevice({
      id: 'device-uuid',
      device_uid: 'agent-installation-1',
      hostname: 'OFFICE-PC',
      ip_address: '10.1.2.3',
      operating_system: 'Windows',
      os_version: '11',
      architecture: 'x64',
      agent_version: '1',
      enrollment_status: 'assigned',
      connection_status: 'online',
      first_seen_at: '2026-01-01T00:00:00Z',
      last_seen_at: null,
      employee_id: employeeId,
      employee_code: '70192',
      employee_name: null,
      employee_ec_number: 'EC-70192',
      employee_category: 'L2',
      department_id: 'team-1',
    }),
  ]);
  const [employee] = data.getOperationalEmployees();
  assert.equal(employee.id, employeeId);
  assert.equal(employee.name, '70192');
  assert.equal(employee.ecNumber, 'EC-70192');
  assert.equal(employee.category, 'L2');
  assert.equal(employee.devices[0].assignment.employeeId, employeeId);
  assert.equal(employee.devices[0].deviceUid, 'agent-installation-1');
  data.clearOperationalData();
});

test('sidebar keeps the primary brand without a duplicate bottom signature', () => {
  const app = readFileSync(new URL('../src/App.tsx', import.meta.url), 'utf8');
  assert.match(app, /className={`sidebar__brand/);
  assert.doesNotMatch(app, /BrandSignature|sidebar-signature/);
});

test('device connectivity mapping distinguishes missing and stale heartbeat states', () => {
  const data = load('../src/data/operational.ts', {
    '../lib/api/client': { api: {} },
  });
  const base = {
    id: 'device-1',
    device_uid: 'installation-1',
    hostname: 'PC-1',
    enrollment_status: 'unassigned',
    first_seen_at: '2026-01-01T00:00:00Z',
    last_seen_at: null,
  };
  assert.equal(
    data.mapApiDevice({ ...base, connection_status: 'never_connected' })
      .connectionStatus,
    'Never connected',
  );
  assert.equal(
    data.mapApiDevice({ ...base, connection_status: 'stale' }).connectionStatus,
    'Stale',
  );
});

test('received heartbeat with an unqualified timestamp is not mislabeled never received', () => {
  const data = load('../src/data/operational.ts', {
    '../lib/api/client': { api: {} },
  });
  const base = {
    id: 'device-1',
    device_uid: 'installation-1',
    hostname: 'PC-1',
    enrollment_status: 'unassigned',
    connection_status: 'online',
    first_seen_at: '2026-10-22T00:00:00Z',
  };
  assert.equal(data.mapApiDevice({ ...base, last_seen_at: null }).lastSeen, '');
  assert.equal(
    data.mapApiDevice({ ...base, last_seen_at: '2026-10-22T00:00:00' })
      .lastSeen,
    'Timestamp unavailable',
  );
  assert.match(
    data.mapApiDevice({ ...base, last_seen_at: '2026-10-22T00:00:00Z' })
      .lastSeen,
    /IST$/,
  );
});

async function employeeForms(hash) {
  const source = readFileSync(
    new URL('../src/components/Employees.tsx', import.meta.url),
    'utf8',
  );
  const { outputText } = ts.transpileModule(source, {
    compilerOptions: {
      module: ts.ModuleKind.CommonJS,
      target: ts.ScriptTarget.ES2022,
      jsx: ts.JsxEmit.ReactJSX,
    },
  });
  const existing = {
    id: 'existing-id',
    employeeCode: 'TEST-001',
    name: 'Test Employee',
    displayName: 'Test Employee',
    ecNumber: 'EC-OLD',
    category: 'Employee',
    departmentId: 'tech-infra',
    devices: [],
  };
  const departments = [
    { id: 'tech-infra', name: 'Tech Infra', status: 'Active' },
  ];
  const requests = [];
  const updates = [];
  const hooks = [];
  const effects = [];
  const completedEffects = new Set();
  let cursor = 0;
  const jsx = (type, props) => ({ type, props: props ?? {} });
  const react = {
    useState(initial) {
      const index = cursor++;
      if (!(index in hooks))
        hooks[index] = typeof initial === 'function' ? initial() : initial;
      return [
        hooks[index],
        (next) => {
          hooks[index] = typeof next === 'function' ? next(hooks[index]) : next;
        },
      ];
    },
    useRef(initial) {
      const index = cursor++;
      if (!(index in hooks)) hooks[index] = { current: initial };
      return hooks[index];
    },
    useMemo(factory) {
      cursor++;
      return factory();
    },
    useEffect(effect) {
      const index = cursor++;
      if (!completedEffects.has(index)) {
        completedEffects.add(index);
        effects.push(effect);
      }
    },
  };
  const exports = {};
  const location = { hash };
  runInNewContext(outputText, {
    exports,
    window: {
      location,
      setTimeout: (callback) => {
        callback();
        return 0;
      },
      clearTimeout() {},
      addEventListener() {},
      removeEventListener() {},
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

      if (name === 'react') return react;
      if (name === 'react/jsx-runtime')
        return { jsx, jsxs: jsx, Fragment: 'fragment' };
      if (name === '../data/operational')
        return {
          getManagedDevices: () => [],
          getOperationalDepartments: () => departments,
          getOperationalEmployees: () => [existing],
          addOperationalEmployee() {},
          updateOperationalEmployee: async (_id, value) => {
            updates.push(value);
            requests.push({ method: 'PATCH', payload: value });
            return { ...value, id: existing.id, ec_number: existing.ecNumber };
          },
          mapApiDepartment: (value) => value,
          setOperationalDepartments() {},
          mapApiDevice: (value) => value,
          setManagedDevices() {},
        };
      if (name === '../lib/api/client')
        return {
          api: {
            departments: async () => departments,
            employeeDirectory: async () => ({
              items: [],
              total: 0,
              page: 1,
              page_size: 20,
              counts: { total: 0, active: 0, inactive: 0 },
            }),
            employeeCategories: async () => ['Employee'],
            createEmployee: async (payload) => {
              requests.push({ method: 'POST', payload });
              return { ...payload, id: 'created-id', ec_number: null };
            },
            updateEmployee: async (_id, payload) => {
              requests.push({ method: 'PATCH', payload });
              return {
                ...payload,
                ec_number: 'EC-OLD',
              };
            },
          },
          apiErrorMessage: (error) => error.message,
        };
      if (name === './Toast') return { useToast: () => () => {} };
      if (name === './SearchInput') return { default: () => 'Search' };
      if (name === './DirectoryRetryButton') return retryButton;
      throw new Error(`Unexpected import: ${name}`);
    },
  });
  const render = () => {
    cursor = 0;
    return exports.default({
      headingRef: null,
      isSuperAdmin: true,
      can: () => true,
    });
  };
  render();
  for (const effect of effects) effect();
  await setImmediate();
  return { render, requests, updates, location };
}

function textOf(node) {
  if (node == null || typeof node === 'boolean') return '';
  if (Array.isArray(node)) return node.map(textOf).join(' ');
  if (typeof node !== 'object') return String(node);
  if (typeof node.type === 'function') return textOf(node.type(node.props));
  return textOf(node.props?.children);
}

function findNode(node, predicate) {
  if (node == null || typeof node !== 'object') return null;
  if (Array.isArray(node)) {
    for (const item of node) {
      const found = findNode(item, predicate);
      if (found) return found;
    }
    return null;
  }
  if (predicate(node)) return node;
  return findNode(node.props?.children, predicate);
}

test('global Add Employee submits Employee ID without an EC value', async () => {
  const fixture = await employeeForms('#/employees');
  const add = findNode(
    fixture.render(),
    (node) => node.type === 'button' && textOf(node) === 'Add Employee',
  );
  assert.ok(add);
  add.props.onClick();
  let form = findNode(
    fixture.render(),
    (node) => node.type === 'form' && textOf(node).includes('Create Employee'),
  );
  assert.ok(form);
  assert.doesNotMatch(textOf(form), /EC Number|EC number/);
  findNode(
    form,
    (node) => node.type === 'input' && node.props.required,
  ).props.onChange({
    target: { value: 'TEST-NEW' },
  });
  form = findNode(
    fixture.render(),
    (node) => node.type === 'form' && textOf(node).includes('Create Employee'),
  );
  await form.props.onSubmit({ preventDefault() {} });
  assert.equal(fixture.requests.length, 1);
  assert.equal(fixture.requests[0].payload.employee_code, 'TEST-NEW');
  assert.equal(Object.hasOwn(fixture.requests[0].payload, 'ec_number'), false);
  assert.equal(fixture.location.hash, '#/employees/created-id');
});

test('global Edit Employee omits EC while retaining the returned stored value', async () => {
  const fixture = await employeeForms('#/employees?employee=existing-id');
  const edit = findNode(
    fixture.render(),
    (node) => node.type === 'button' && textOf(node) === 'Edit Employee',
  );
  assert.ok(edit);
  edit.props.onClick();
  const form = findNode(
    fixture.render(),
    (node) => node.type === 'form' && textOf(node).includes('Edit Employee'),
  );
  assert.ok(form);
  assert.doesNotMatch(textOf(form), /EC Number|EC number/);
  await form.props.onSubmit({ preventDefault() {} });
  assert.equal(fixture.requests.length, 1);
  assert.equal(fixture.requests[0].payload.employee_code, 'TEST-001');
  assert.equal(Object.hasOwn(fixture.requests[0].payload, 'ec_number'), false);
  assert.equal(Object.hasOwn(fixture.updates[0], 'ec_number'), false);
});
