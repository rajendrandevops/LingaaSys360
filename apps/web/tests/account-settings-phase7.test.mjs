import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { URL, URLSearchParams } from 'node:url';
import { runInNewContext } from 'node:vm';
import ts from 'typescript';

function find(node, predicate) {
  if (!node || typeof node !== 'object') return null;
  if (Array.isArray(node)) {
    for (const item of node) {
      const found = find(item, predicate);
      if (found) return found;
    }
    return null;
  }
  return predicate(node) ? node : find(node.props?.children, predicate);
}

async function account(section = 'password', policyFails = false) {
  const states = [],
    refs = [],
    effects = [],
    calls = [],
    notices = [];
  let cursor = 0,
    refCursor = 0,
    finish;
  const pending = new Promise((resolve, reject) => {
    finish = { resolve, reject };
  });
  const user = {
    id: 'synthetic',
    username: 'fixture',
    display_name: 'Fixture Name',
    roles: [],
    permissions: [],
    is_super_admin: false,
  };
  const location = { hash: '#/account?section=' + section };
  const react = {
    useState(initial) {
      const slot = cursor++;
      if (!(slot in states)) states[slot] = slot === 10 ? false : initial;
      return [
        states[slot],
        (value) => {
          states[slot] =
            typeof value === 'function' ? value(states[slot]) : value;
        },
      ];
    },
    useRef(initial) {
      const slot = refCursor++;
      return (refs[slot] ??= { current: initial });
    },
    useEffect(fn) {
      if (fn.toString().includes('.passwordPolicy()') && !effects.length)
        effects.push(fn);
    },
    useMemo: (fn) => fn(),
  };
  const jsx = (type, props) => ({ type, props: props ?? {} });
  const exports = {};
  runInNewContext(
    ts.transpileModule(
      readFileSync(
        new URL('../src/components/AdministrationPage.tsx', import.meta.url),
        'utf8',
      ),
      {
        compilerOptions: {
          module: ts.ModuleKind.CommonJS,
          target: ts.ScriptTarget.ES2022,
          jsx: ts.JsxEmit.ReactJSX,
        },
      },
    ).outputText,
    {
      exports,
      URLSearchParams,
      window: { location },
      require(name) {
        if (name === 'react') return react;
        if (name === 'react/jsx-runtime') return { jsx, jsxs: jsx };
        if (name.endsWith('.css')) return {};
        if (name === '../navigation')
          return { pages: { account: { label: 'Account' } } };
        if (name === '../lib/tabs')
          return {
            useTabs: () => ({
              listProps: {},
              panelProps: { role: 'tabpanel' },
              getTabProps: () => ({}),
            }),
          };
        if (name === '../lib/routes') return { accountSection: () => section };
        if (name === '../lib/date-time')
          return { formatIstTimestamp: () => '' };
        if (name === '../lib/password-policy')
          return {
            passwordRequirements: () => 'Synthetic policy',
            passwordPolicyErrors: (value) => (value ? [] : ['Required']),
            passwordConfirmationError: (value, confirmation) =>
              value === confirmation ? null : 'Mismatch',
          };
        if (name === '../lib/api/client')
          return {
            api: {
              passwordPolicy: async () => {
                if (policyFails) throw Error('Synthetic policy unavailable');
                return { minimum_length: 12 };
              },
              changePassword: (payload) => {
                calls.push(payload);
                return pending;
              },
            },
            apiErrorMessage: (error) => error.message,
          };
        if (name === './Toast')
          return { useToast: () => (message) => notices.push(message) };
        if (
          [
            './PasskeySecurity',
            './SearchInput',
            './Skeleton',
            './AgentInventory',
          ].includes(name)
        )
          return { default: () => null };
        throw Error('Unexpected dependency: ' + name);
      },
    },
  );
  function render() {
    cursor = 0;
    refCursor = 0;
    return exports.default({
      page: 'account',
      currentUser: user,
      headingRef: null,
    });
  }
  render();
  effects[0]();
  await Promise.resolve();
  function input(autocomplete) {
    return find(
      render(),
      (n) => n.type === 'input' && n.props.autoComplete === autocomplete,
    );
  }
  function fill() {
    input('current-password').props.onChange({
      target: { value: 'SYNTHETIC_CURRENT' },
    });
    input('new-password').props.onChange({
      target: { value: 'SYNTHETIC_NEXT' },
    });
    find(
      render(),
      (n) => n.type === 'input' && n.props.value === '',
    ).props.onChange({ target: { value: 'SYNTHETIC_NEXT' } });
  }
  const form = () => find(render(), (n) => n.type === 'form');
  return { render, form, input, fill, calls, notices, finish, location };
}

test('password change suppresses overlapping submissions and exposes pending state', async () => {
  const f = await account();
  f.fill();
  const submit = f.form().props.onSubmit;
  const first = submit({ preventDefault() {} });
  void submit({ preventDefault() {} });
  assert.equal(f.calls.length, 1);
  assert.equal(f.form().props['aria-busy'], true);
  assert.equal(f.notices.length, 0);
  f.finish.resolve({});
  await first;
  assert.equal(f.location.hash, '#/login');
  assert.equal(f.input('current-password').props.value, '');
  assert.equal(f.input('new-password').props.value, '');
});

test('rejected password change announces failure, releases pending state and permits retry', async () => {
  const f = await account();
  f.fill();
  const attempt = f.form().props.onSubmit({ preventDefault() {} });
  f.finish.reject(Error('Synthetic reauthentication required'));
  await attempt;
  assert.equal(f.form().props['aria-busy'], false);
  assert.equal(f.notices.length, 0);
  assert.equal(f.location.hash.includes('/account'), true);
  assert.ok(
    find(
      f.render(),
      (n) =>
        n.props.role === 'alert' &&
        n.props.children === 'Synthetic reauthentication required',
    ),
  );
});

test('password cancel clears secrets without sending a request', async () => {
  const f = await account();
  f.fill();
  const cancel = find(
    f.render(),
    (n) =>
      n.type === 'button' && n.props.children === 'Cancel password changes',
  );
  assert.ok(cancel);
  cancel.props.onClick();
  assert.equal(f.input('current-password').props.value, '');
  assert.equal(f.input('new-password').props.value, '');
  assert.equal(f.calls.length, 0);
});

test('profile cancel restores current server profile and clears reauthentication input', async () => {
  const f = await account('profile');
  f.input('username').props.onChange({ target: { value: 'edited-name' } });
  f.input('current-password').props.onChange({
    target: { value: 'SYNTHETIC_CURRENT' },
  });
  const cancel = find(
    f.render(),
    (n) => n.type === 'button' && n.props.children === 'Cancel profile changes',
  );
  assert.ok(cancel);
  cancel.props.onClick();
  assert.equal(f.input('username').props.value, 'fixture');
  assert.equal(f.input('current-password'), null);
});

test('failed password policy load offers retry instead of an indefinite loading message', async () => {
  const f = await account('password', true);
  assert.ok(
    find(
      f.render(),
      (n) =>
        n.type === 'button' &&
        n.props.children === 'Retry password requirements',
    ),
  );
  assert.doesNotMatch(
    JSON.stringify(f.render()),
    /Loading password requirements/,
  );
});
