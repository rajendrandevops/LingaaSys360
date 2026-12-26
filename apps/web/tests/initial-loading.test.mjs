import { brandingModule } from './branding-fixture.mjs';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { setImmediate } from 'node:timers/promises';
import { URL, URLSearchParams } from 'node:url';
import { runInNewContext } from 'node:vm';
import ts from 'typescript';

const source = readFileSync(new URL('../src/App.tsx', import.meta.url), 'utf8');
const ast = ts.createSourceFile(
  'App.tsx',
  source,
  ts.ScriptTarget.Latest,
  true,
  ts.ScriptKind.TSX,
);
const names = [];
function visit(node) {
  if (
    ts.isVariableDeclaration(node) &&
    ts.isArrayBindingPattern(node.name) &&
    node.initializer &&
    ts.isCallExpression(node.initializer) &&
    node.initializer.expression.getText(ast) === 'useState'
  )
    names.push(node.name.elements[0].name.getText(ast));
  ts.forEachChild(node, visit);
}
visit(ast);
function compile(text) {
  return ts.transpileModule(text, {
    compilerOptions: {
      module: ts.ModuleKind.CommonJS,
      target: ts.ScriptTarget.ES2022,
      jsx: ts.JsxEmit.ReactJSX,
    },
  }).outputText;
}
function harness({
  me = async () => ({ id: 'synthetic', is_super_admin: true, permissions: [] }),
  hash = '#/dashboard',
} = {}) {
  const values = new Map();
  const storage = {
    getItem: (key) => values.get(key) ?? null,
    setItem: (key, value) => values.set(key, value),
    removeItem: (key) => values.delete(key),
  };
  const window = {
    location: { hash },
    localStorage: storage,
    sessionStorage: storage,
  };
  const states = {},
    effects = [],
    calls = { me: 0, hydrate: 0, clear: 0, clearAuth: 0 };
  let cursor = 0;
  const jsx = (type, props) => ({ type, props: props ?? {} });
  const react = {
    lazy: () => () => null,
    Suspense: 'Suspense',
    useState(initial) {
      const key = names[cursor++];
      states[key] = typeof initial === 'function' ? initial() : initial;
      return [
        states[key],
        (next) => {
          states[key] = typeof next === 'function' ? next(states[key]) : next;
        },
      ];
    },
    useRef: (initial) => ({ current: initial }),
    useEffect: (effect, deps) => effects.push({ effect, deps }),
  };
  const load = (path) => {
    const exports = {};
    runInNewContext(
      compile(readFileSync(new URL(path, import.meta.url), 'utf8')),
      { exports, window, URLSearchParams },
    );
    return exports;
  };
  const routes = load('../src/lib/routes.ts'),
    navigation = load('../src/navigation.ts'),
    settings = load('../src/lib/settings.ts');
  const exports = {};
  runInNewContext(compile(source), {
    exports,
    window,
    require(name) {
      if (name === '../lib/branding' || name === './lib/branding')
        return brandingModule;
      if (name === 'react') return react;
      if (name === 'react/jsx-runtime')
        return { jsx, jsxs: jsx, Fragment: 'fragment' };
      if (name === './navigation') return navigation;
      if (name === './lib/routes') return routes;
      if (name === './lib/settings') return settings;
      if (name === './components/ui')
        return { Icon: () => null, BrandLogo: () => null };
      if (name.startsWith('./components/')) return { default: () => null };
      if (name === './lib/session') return { watchSession: () => () => {} };
      if (name === './lib/account-menu')
        return { bindAccountMenuDismissal: () => () => {} };
      if (name === './data/operational')
        return {
          clearOperationalData: () => calls.clear++,
          hydrateOperationalData: () => {
            calls.hydrate++;
            throw new Error('Inventory is unavailable');
          },
        };
      if (name === './lib/api/client')
        return {
          api: {
            me: () => {
              calls.me++;
              return me();
            },
          },
          clearAccessToken: () => calls.clearAuth++,
          apiErrorMessage: (error) => error.message,
        };
      throw new Error(`Unexpected import: ${name}`);
    },
  });
  exports.default();
  const bootstrap = effects.find(
    ({ deps }) => deps?.length === 1 && deps[0] === states.auth,
  );
  assert.ok(bootstrap);
  return { states, calls, window, start: bootstrap.effect };
}

test('validated Dashboard bootstrap becomes usable without inventory availability', async () => {
  const h = harness();
  h.start();
  await setImmediate();
  assert.equal(h.calls.me, 1);
  assert.equal(h.calls.hydrate, 0);
  assert.equal(h.states.serviceState, 'online');
  assert.equal(h.states.currentUser.id, 'synthetic');
});
test('restricted profile still requires validation and does not preload lists', async () => {
  const profile = {
    id: 'restricted',
    is_super_admin: false,
    permissions: ['dashboard:view'],
  };
  const h = harness({ me: async () => profile });
  h.start();
  await setImmediate();
  assert.equal(h.calls.me, 1);
  assert.equal(h.calls.hydrate, 0);
  assert.equal(h.states.currentUser, profile);
});
test('401 preserves login redirect and cache/session clearing', async () => {
  const h = harness({
    me: async () => {
      throw Object.assign(new Error('Expired'), { status: 401 });
    },
  });
  h.start();
  await setImmediate();
  assert.equal(h.window.location.hash, '#/login');
  assert.equal(h.states.serviceState, 'auth');
  assert.equal(h.calls.clear, 1);
  assert.equal(h.calls.clearAuth, 1);
});
test('validation service failure stays an error, never an authenticated screen', async () => {
  const h = harness({
    me: async () => {
      throw Object.assign(new Error('Validation unavailable'), { status: 503 });
    },
  });
  h.start();
  await setImmediate();
  assert.equal(h.states.serviceState, 'error');
  assert.equal(h.states.currentUser, null);
  assert.equal(h.calls.clear, 1);
});
test('unmounted bootstrap cannot apply a late profile', async () => {
  let release;
  const h = harness({
    me: () =>
      new Promise((resolve) => {
        release = resolve;
      }),
  });
  const cleanup = h.start();
  cleanup();
  release({ id: 'late', is_super_admin: true, permissions: [] });
  await setImmediate();
  assert.equal(h.states.currentUser, null);
  assert.equal(h.calls.hydrate, 0);
});
test('login-route session restoration still validates its profile', async () => {
  const h = harness({ hash: '#/login' });
  h.start();
  await setImmediate();
  assert.equal(h.calls.me, 1);
  assert.equal(h.calls.hydrate, 0);
  assert.equal(h.window.location.hash, '#/dashboard');
});
