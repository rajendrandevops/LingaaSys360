import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { URL, URLSearchParams } from 'node:url';
import { runInNewContext } from 'node:vm';
import ts from 'typescript';

function compile(relative, jsx = false) {
  const source = readFileSync(new URL(relative, import.meta.url), 'utf8');
  return ts.transpileModule(source, {
    compilerOptions: {
      module: ts.ModuleKind.CommonJS,
      target: ts.ScriptTarget.ES2022,
      jsx: jsx ? ts.JsxEmit.ReactJSX : undefined,
    },
  }).outputText;
}
function load(relative, globals = {}, jsx = false) {
  const exports = {};
  runInNewContext(compile(relative, jsx), { exports, ...globals });
  return exports;
}
const jsx = (type, props) => ({ type, props: props ?? {} });
function find(tree, predicate) {
  if (tree == null || typeof tree !== 'object') return null;
  if (Array.isArray(tree)) {
    for (const item of tree) {
      const result = find(item, predicate);
      if (result) return result;
    }
    return null;
  }
  if (predicate(tree)) return tree;
  return find(tree.props?.children, predicate);
}

test('application shell resets account and mobile menus on navigation and manual logout', () => {
  const source = readFileSync(
    new URL('../src/App.tsx', import.meta.url),
    'utf8',
  );
  assert.match(
    source,
    /const \[accountMenuOpen, setAccountMenuOpen\] = useState\(false\)/,
  );
  assert.match(
    source,
    /const onHash = \(\) => \{[\s\S]*?setMobileOpen\(false\);\s*setAccountMenuOpen\(false\)/,
  );
  assert.match(
    source,
    /async function signOut\(\) \{\s*clearReturnRoute\(\);\s*setAccountMenuOpen\(false\);\s*setMobileOpen\(false\)/,
  );
  assert.match(source, /redirectToLogin\(message, false\)/);
  assert.match(source, /aria-expanded=\{accountMenuOpen\}/);
});

test('account menu dismisses on outside pointer and Escape, then removes listeners', () => {
  const listeners = new Map();
  const owner = {
    addEventListener: (name, listener) => listeners.set(name, listener),
    removeEventListener: (name, listener) => {
      if (listeners.get(name) === listener) listeners.delete(name);
    },
  };
  let closed = 0;
  let focused = 0;
  const inside = {};
  const helper = load('../src/lib/account-menu.ts');
  const cleanup = helper.bindAccountMenuDismissal(
    { contains: (target) => target === inside },
    { focus: () => focused++ },
    () => closed++,
    owner,
  );
  listeners.get('pointerdown')({ target: inside });
  assert.equal(closed, 0);
  listeners.get('pointerdown')({ target: {} });
  assert.equal(closed, 1);
  let prevented = 0;
  listeners.get('keydown')({
    key: 'Escape',
    preventDefault: () => prevented++,
  });
  assert.equal(closed, 2);
  assert.equal(focused, 1);
  assert.equal(prevented, 1);
  cleanup();
  assert.equal(listeners.size, 0);
});

test('login following a cleared manual return route opens Dashboard', async () => {
  const location = { hash: '#/login' };
  const values = new Map();
  const window = {
    location,
    sessionStorage: {
      setItem: (key, value) => values.set(key, value),
      getItem: (key) => values.get(key),
      removeItem: (key) => values.delete(key),
    },
  };
  const routes = load('../src/lib/routes.ts', { window, URLSearchParams });
  routes.rememberRoute('#/screenshots');
  routes.clearReturnRoute();
  let meCalls = 0;
  let stateIndex = 0;
  const react = {
    useState(initial) {
      const index = stateIndex++;
      return [index === 0 ? false : initial, () => {}];
    },
    useEffect() {},
  };
  const auth = load(
    '../src/components/AuthPreview.tsx',
    {
      window,
      require: (name) => {
        if (name.endsWith('.css')) return {};
        if (name === 'react') return react;
        if (name === 'react/jsx-runtime')
          return { jsx, jsxs: jsx, Fragment: 'fragment' };
        if (name === '../lib/routes') return routes;
        if (name === '../lib/authentication')
          return { validVerificationCode: () => true };
        if (name === '../lib/password-policy')
          return {
            PASSWORD_REQUIREMENTS: '',
            passwordPolicyErrors: () => [],
            passwordConfirmationError: () => null,
          };
        if (name === '../lib/api/client')
          return {
            api: {
              login: async () => ({ authentication_state: 'authenticated' }),
              me: async () => {
                meCalls++;
                return { is_super_admin: true, permissions: [] };
              },
            },
            pendingAuthentication: () => ({ state: null, token: null }),
            clearAccessToken() {},
            apiErrorMessage: (error) => error.message,
          };
        if (name === './ui') return { BrandMark: () => null };
        if (name === 'qrcode') return { toDataURL: async () => '' };
        throw new Error(`Unexpected import: ${name}`);
      },
    },
    true,
  );
  const tree = auth.default({
    screen: 'login',
    logo: null,
    canRestoreRoute: () => true,
  });
  const form = find(
    tree,
    (node) => node.type === 'form' && node.props.onSubmit,
  );
  assert.ok(form);
  await form.props.onSubmit({ preventDefault() {} });
  assert.equal(location.hash, '#/dashboard');
  assert.equal(meCalls, 1);
});

test('My Account routes show one section and keep password and MFA controls reachable', () => {
  const routes = load('../src/lib/routes.ts', { URLSearchParams });
  const user = {
    display_name: 'Fixture Admin',
    username: 'fixture',
    is_super_admin: true,
    permissions: [],
    roles: ['Super Admin'],
    two_factor_method: 'totp',
    two_factor_required: true,
  };
  const pages = {
    account: { label: 'Account', description: 'Account settings' },
  };
  for (const [hash, expectedPanel, hasPasswordForm, hasMfaLink] of [
    ['#/account', 'Profile', false, false],
    ['#/account?section=password', 'Change Password', true, false],
    ['#/account?section=security', 'Security / 2FA', false, true],
  ]) {
    let stateIndex = 0;
    const react = {
      useState(initial) {
        const index = stateIndex++;
        return [index === 11 ? false : initial, () => {}];
      },
      useRef: () => ({ current: null }),
      useEffect() {},
      useMemo: (factory) => factory(),
    };
    const page = load(
      '../src/components/AdministrationPage.tsx',
      {
        URLSearchParams,
        window: { location: { hash } },
        require: (name) => {
          if (name.endsWith('.css')) return {};
          if (name === 'react') return react;
          if (name === 'react/jsx-runtime')
            return { jsx, jsxs: jsx, Fragment: 'fragment' };
          if (name === '../navigation') return { pages };
          if (name === '../lib/routes') return routes;
          if (name === '../lib/api/client')
            return { api: {}, apiErrorMessage: (error) => error.message };
          if (name === '../lib/date-time')
            return { formatIstTimestamp: () => '—' };
          if (name === '../lib/password-policy')
            return {
              PASSWORD_REQUIREMENTS: '',
              passwordPolicyErrors: () => [],
              passwordConfirmationError: () => null,
            };
          if (name === './Toast') return { useToast: () => () => {} };
          if (name === './Skeleton') return { default: () => null };
          if (name === './SearchInput') return { default: () => null };
          throw new Error(`Unexpected import: ${name}`);
        },
      },
      true,
    );
    const tree = page.default({
      page: 'account',
      currentUser: user,
      headingRef: null,
    });
    assert.ok(
      find(
        tree,
        (node) =>
          node.props?.role === 'tabpanel' &&
          node.props?.['aria-label'] === expectedPanel,
      ),
    );
    assert.equal(
      Boolean(
        find(tree, (node) => node.type === 'form' && node.props.onSubmit),
      ),
      hasPasswordForm,
    );
    assert.equal(
      Boolean(
        find(
          tree,
          (node) =>
            node.type === 'a' &&
            node.props.href === '#/settings?section=security',
        ),
      ),
      hasMfaLink,
    );
  }
});
