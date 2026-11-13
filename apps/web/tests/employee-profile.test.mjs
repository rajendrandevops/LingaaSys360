import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import test from 'node:test';
import { setImmediate } from 'node:timers/promises';
import { URL, URLSearchParams } from 'node:url';
import { runInNewContext } from 'node:vm';
import ts from 'typescript';

const requireLocal = createRequire(import.meta.url);
const source = readFileSync(
  new URL('../src/components/EmployeeDetail.tsx', import.meta.url),
  'utf8',
);
const { outputText } = ts.transpileModule(source, {
  compilerOptions: {
    module: ts.ModuleKind.CommonJS,
    target: ts.ScriptTarget.ES2022,
    jsx: ts.JsxEmit.ReactJSX,
  },
});
const id = '123e4567-e89b-12d3-a456-426614174000';
const routes = readFileSync(
  new URL('../src/lib/routes.ts', import.meta.url),
  'utf8',
);
const { outputText: routesJs } = ts.transpileModule(routes, {
  compilerOptions: {
    module: ts.ModuleKind.CommonJS,
    target: ts.ScriptTarget.ES2022,
  },
});
const routeExports = {};
runInNewContext(routesJs, { exports: routeExports, URLSearchParams });

function render(
  permissions,
  hash = `#/employees/${id}/activity?department=tech-infra`,
) {
  const exports = {};
  runInNewContext(outputText, {
    exports,
    window: { location: { hash } },
    URLSearchParams,
    require: (name) => {
      if (name === './EmployeeEndpointSecurity') return { default: () => null };
      if (name === './DeviceDetailsDrawer') return { default: () => null };
      if (name.endsWith('.css')) return {};
      if (name === '../lib/api/client')
        return { api: {}, apiErrorMessage: () => 'Unavailable' };
      if (name === '../lib/routes') return routeExports;
      if (name === '../data/operational')
        return { cacheOperationalEmployee: () => {} };
      if (name === '../lib/date-time') return { formatIstTimestamp: () => '—' };
      if (name === './Toast') return { useToast: () => () => {} };
      if (name === './ui')
        return { Icon: () => createElement('span', null, 'icon') };
      if (name === './Skeleton')
        return {
          default: () => createElement('span', null, 'Loading placeholders'),
        };
      if (name === './EmployeeActivityTimeline')
        return { default: () => createElement('span', null, 'Timeline') };
      if (name === 'react' || name === 'react/jsx-runtime')
        return requireLocal(name);
      throw new Error(`Unexpected import: ${name}`);
    },
  });
  return renderToStaticMarkup(
    createElement(exports.default, {
      employeeId: id,
      currentUser: { is_super_admin: false, permissions },
      headingRef: null,
      initialTab: routeExports.employeeRoute(hash).tab,
    }),
  );
}

test('employee profile starts in loading state with employee-scoped navigation', () => {
  const html = render([
    'employees:view',
    'devices:view',
    'activity:view',
    'attendance:view',
  ]);
  assert.match(html, /Loading placeholders/);
  assert.match(html, /Employee Detail/);
  assert.match(html, /aria-label="Employee sections"/);
  assert.match(html, /<option value="activity" selected="">Activity<\/option>/);
  assert.match(html, /<option value="attendance">Attendance<\/option>/);
  assert.match(
    html,
    new RegExp(
      `href="#/employees/${id}/activity\\?department=tech-infra" aria-current="page"`,
    ),
  );
  assert.match(html, /Back to Department Employees/);
  assert.doesNotMatch(html, /employees\/some-other-employee/);
});

test('direct profile link has a global back action and no invented department', () => {
  const html = render(['employees:view', 'activity:view'], `#/employees/${id}`);
  assert.match(html, /Back to Employees/);
  assert.match(html, new RegExp(`href="#/employees/${id}/activity"`));
  assert.doesNotMatch(html, /department=tech-infra/);
});

test('sections without permission are hidden and direct deep link is restricted', () => {
  const html = render(['employees:view']);
  assert.doesNotMatch(html, new RegExp(`employees/${id}/activity\\?`));
  assert.match(html, /Your role does not include permission for this section/);
  assert.doesNotMatch(html, /Timeline/);
});

async function renderAfterRequests({
  profile,
  devices,
  tab = 'overview',
  permissions = ['employees:view', 'agents:view', 'employees:edit'],
  capture,
}) {
  const hooks = [];
  const completedEffects = new Set();
  const pendingEffects = [];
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
    useEffect(effect) {
      const index = cursor++;
      if (!completedEffects.has(index)) {
        completedEffects.add(index);
        pendingEffects.push(effect);
      }
    },
  };
  const exports = {};
  const hash = `#/employees/${id}/${tab}?department=tech-infra`;
  const location = { hash };
  runInNewContext(outputText, {
    exports,
    window: { location },
    URLSearchParams,
    require: (name) => {
      if (name === './EmployeeEndpointSecurity') return { default: () => null };
      if (name === './DeviceDetailsDrawer') return { default: () => null };
      if (name.endsWith('.css')) return {};
      if (name === 'react') return react;
      if (name === 'react/jsx-runtime')
        return { jsx, jsxs: jsx, Fragment: 'fragment' };
      if (name === '../lib/routes') return routeExports;
      if (name === '../data/operational')
        return {
          cacheOperationalEmployee: (saved) => {
            assert.equal(saved.id, id);
          },
        };
      if (name === '../lib/date-time') return { formatIstTimestamp: () => '—' };
      if (name === '../lib/api/client')
        return {
          api: {
            employeeCategories: async () => ['Employee'],
            departments: async () => [],
            getEmployeeById: () => profile,
            employeeDevicesById: () => devices,
            updateEmployee: async (_employeeId, payload) => {
              capture?.push(payload);
              return { ...(await profile), ...payload };
            },
          },
          apiErrorMessage: (error) => error.message,
        };
      if (name === './Toast') return { useToast: () => () => {} };
      if (name === './ui') return { Icon: () => 'icon' };
      if (name === './Skeleton')
        return { default: () => 'Loading placeholders' };
      if (name === './EmployeeActivityTimeline')
        return { default: () => 'Timeline' };
      throw new Error(`Unexpected import: ${name}`);
    },
  });
  const props = {
    employeeId: id,
    currentUser: {
      is_super_admin: false,
      permissions,
    },
    headingRef: null,
    initialTab: tab,
  };
  cursor = 0;
  exports.default(props);
  for (const effect of pendingEffects) effect();
  await setImmediate();
  cursor = 0;
  const tree = exports.default(props);
  if (capture) {
    capture.location = location;
    capture.rerender = () => {
      cursor = 0;
      return exports.default(props);
    };
  }
  return tree;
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

function visibleText(node) {
  if (node == null || typeof node === 'boolean') return '';
  if (Array.isArray(node)) return node.map(visibleText).join(' ');
  if (typeof node !== 'object') return String(node);
  if (typeof node.type === 'function')
    return visibleText(node.type(node.props));
  return visibleText(node.props?.children);
}

function countAlerts(node) {
  if (node == null || typeof node !== 'object') return 0;
  if (Array.isArray(node))
    return node.reduce((count, child) => count + countAlerts(child), 0);
  return (
    (node.props?.role === 'alert' ? 1 : 0) + countAlerts(node.props?.children)
  );
}

const employee = {
  id,
  employee_code: 'TEST-001',
  display_name: 'Test Employee',
  ec_number: 'EC-001',
  category: 'Employee',
  department_name: 'Tech Infra',
  status: 'active',
  assignment: null,
  created_at: '2026-01-01T00:00:00Z',
};

test('device failure leaves employee identity and editing available without inventing devices', async () => {
  const tree = await renderAfterRequests({
    profile: Promise.resolve(employee),
    devices: Promise.reject(new Error('Device API failed')),
  });
  const text = visibleText(tree);
  assert.match(text, /Test Employee/);
  assert.match(text, /Employee ID\s+TEST-001/);
  assert.doesNotMatch(text, /EC-001|EC number/);
  assert.match(text, /Tech Infra/);
  assert.match(text, /Edit Employee/);
  assert.match(text, /Device details could not be loaded/);
  assert.doesNotMatch(
    text,
    /None assigned|No device assigned|Assigned devices 0/,
  );
  assert.doesNotMatch(text, /Employee detail unavailable/);
  assert.equal(countAlerts(tree), 1);
});

test('editing hides EC number and preserves its stored value by omitting it from PATCH', async () => {
  const capture = [];
  const tree = await renderAfterRequests({
    profile: Promise.resolve(employee),
    devices: Promise.resolve([]),
    capture,
  });
  const editButton = findNode(
    tree,
    (node) => node.type === 'button' && visibleText(node) === 'Edit Employee',
  );
  assert.ok(editButton);
  editButton.props.onClick();
  const openTree = capture.rerender();
  const form = findNode(
    openTree,
    (node) =>
      node.type === 'form' && visibleText(node).includes('Edit Employee'),
  );
  assert.ok(form);
  assert.doesNotMatch(visibleText(form), /EC number|EC-001/);
  await form.props.onSubmit({ preventDefault() {} });
  assert.equal(capture.length, 1);
  assert.equal(capture[0].employee_code, 'TEST-001');
  assert.equal(Object.hasOwn(capture[0], 'ec_number'), false);
});

test('employee identity loads while device details are still pending', async () => {
  const tree = await renderAfterRequests({
    profile: Promise.resolve(employee),
    devices: new Promise(() => {}),
  });
  const text = visibleText(tree);
  assert.match(text, /Test Employee/);
  assert.match(text, /Loading device details/);
  assert.match(text, /Loading assignment/);
  assert.doesNotMatch(text, /No device assigned|Assigned devices 0/);
  assert.equal(countAlerts(tree), 0);
});

test('successful empty device response shows a real zero and no-device state', async () => {
  const tree = await renderAfterRequests({
    profile: Promise.resolve(employee),
    devices: Promise.resolve([]),
  });
  const text = visibleText(tree);
  assert.match(text, /Assigned devices\s+0\s+device\s*s/);
  assert.match(text, /No device assigned/);
  assert.match(text, /Monitoring requires an assigned endpoint/);
  assert.doesNotMatch(text, /Device details could not be loaded/);
  assert.equal(countAlerts(tree), 0);
});

test('employee editing is hidden when the user lacks edit permission', async () => {
  const tree = await renderAfterRequests({
    profile: Promise.resolve(employee),
    devices: Promise.resolve([]),
    permissions: ['employees:view', 'agents:view'],
  });
  assert.doesNotMatch(visibleText(tree), /Edit Employee/);
});

test('section selection retains employee, authoritative department and endpoint context', async () => {
  const capture = [];
  const deviceId = '723e4567-e89b-12d3-a456-426614174000';
  const tree = await renderAfterRequests({
    profile: Promise.resolve({
      ...employee,
      department_id: 'persisted-department',
    }),
    devices: Promise.resolve([{ id: deviceId, hostname: 'Fixture endpoint' }]),
    permissions: ['employees:view', 'devices:view', 'attendance:view'],
    capture,
  });
  const select = findNode(
    tree,
    (node) => node.props?.id === 'emp360-section-select',
  );
  assert.ok(select);
  select.props.onChange({ target: { value: 'attendance' } });
  assert.equal(
    capture.location.hash,
    `#/employees/${id}/attendance?department=persisted-department&device=${deviceId}`,
  );
  const next = capture.rerender();
  const link = findNode(
    next,
    (node) => node.type === 'a' && /Open\s+Attendance/.test(visibleText(node)),
  );
  assert.ok(link);
  assert.equal(
    link.props.href,
    `#/attendance?employee=${id}&device=${deviceId}`,
  );
});

test('agent tab confines device failure to its own panel', async () => {
  const tree = await renderAfterRequests({
    profile: Promise.resolve(employee),
    devices: Promise.reject(new Error('Device API failed')),
    tab: 'agent',
  });
  const text = visibleText(tree);
  assert.match(text, /Test Employee/);
  assert.match(text, /Device details could not be loaded/);
  assert.doesNotMatch(text, /No endpoint agent status is available/);
  assert.equal(countAlerts(tree), 1);
});

test('profile failure is announced once', async () => {
  const tree = await renderAfterRequests({
    profile: Promise.reject(new Error('Profile API failed')),
    devices: Promise.resolve([]),
  });
  const text = visibleText(tree);
  assert.equal(text.match(/Profile API failed/g)?.length, 1);
  assert.match(text, /Employee detail unavailable/);
  assert.equal(countAlerts(tree), 1);
});
