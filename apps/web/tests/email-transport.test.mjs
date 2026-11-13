import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { URL } from 'node:url';
import { runInNewContext } from 'node:vm';
import ts from 'typescript';

const source = readFileSync(
  new URL('../src/components/EmailTransportForm.tsx', import.meta.url),
  'utf8',
);
const compiled = ts.transpileModule(source, {
  compilerOptions: {
    module: ts.ModuleKind.CommonJS,
    target: ts.ScriptTarget.ES2022,
    jsx: ts.JsxEmit.ReactJSX,
  },
}).outputText;

function mount(canConfigure, confirm = () => false) {
  const hooks = [];
  const effects = [];
  const mounted = new Set();
  const calls = [];
  let cursor = 0;
  const react = {
    useState(initial) {
      const index = cursor++;
      if (!(index in hooks)) hooks[index] = initial;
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
      if (!mounted.has(index)) {
        mounted.add(index);
        effects.push(effect);
      }
    },
  };
  const jsx = (type, props) => ({ type, props: props ?? {} });
  const exports = {};
  runInNewContext(compiled, {
    exports,
    window: { confirm },
    require(name) {
      if (name === 'react') return react;
      if (name === 'react/jsx-runtime') return { jsx, jsxs: jsx };
      if (name === '../lib/api/client')
        return {
          api: {
            saveEmailConfiguration: async (payload) =>
              calls.push(['save', payload]),
            testEmailConfiguration: async (recipient) =>
              calls.push(['test', recipient]),
          },
          apiErrorMessage: (error) => error.message,
        };
      throw new Error(`Unexpected import: ${name}`);
    },
  });
  const props = {
    canConfigure,
    onSaved: () => calls.push(['saved']),
    config: {
      host: 'smtp.example.invalid',
      port: 587,
      security_mode: 'starttls',
      sender_address: 'sender@example.invalid',
      sender_display_name: 'Fixture',
      test_recipient: 'authorized@example.invalid',
      timeout_seconds: 10,
      is_enabled: false,
      authentication_configured: true,
      // Even unexpected secret fields must never hydrate credential inputs.
      password: 'synthetic-stored-secret',
      auth_username: 'synthetic-stored-user',
    },
  };
  const render = () => {
    cursor = 0;
    return exports.default(props);
  };
  render();
  for (const effect of effects) effect();
  return { tree: render(), render, calls };
}

function find(node, predicate) {
  if (!node || typeof node !== 'object') return null;
  if (Array.isArray(node)) {
    for (const child of node) {
      const result = find(child, predicate);
      if (result) return result;
    }
    return null;
  }
  return predicate(node) ? node : find(node.props?.children, predicate);
}

test('transport metadata hydrates while stored credentials never populate inputs', () => {
  const { tree } = mount(true);
  assert.ok(
    find(
      tree,
      (node) =>
        node.type === 'input' && node.props.value === 'smtp.example.invalid',
    ),
  );
  const password = find(
    tree,
    (node) => node.type === 'input' && node.props.type === 'password',
  );
  assert.equal(password.props.value, '');
  assert.doesNotMatch(
    JSON.stringify(tree),
    /synthetic-stored-secret|synthetic-stored-user/,
  );
  assert.equal(
    find(tree, (node) => node.type === 'fieldset').props.disabled,
    false,
  );
});

test('view-only transport rejects save and delivery handlers before confirmation or API calls', async () => {
  const { tree, calls } = mount(false, () =>
    assert.fail('Viewer must not reach confirmation'),
  );
  assert.equal(
    find(tree, (node) => node.type === 'fieldset').props.disabled,
    true,
  );
  await tree.props.onSubmit({ preventDefault() {} });
  find(
    tree,
    (node) => node.type === 'button' && node.props.type === 'button',
  ).props.onClick();
  assert.deepEqual(calls, []);
});

test('authorized delivery still requires confirmation before calling its API', () => {
  let confirmations = 0;
  const { tree, calls } = mount(true, () => {
    confirmations++;
    return false;
  });
  find(
    tree,
    (node) => node.type === 'button' && node.props.type === 'button',
  ).props.onClick();
  assert.equal(confirmations, 1);
  assert.deepEqual(calls, []);
});
