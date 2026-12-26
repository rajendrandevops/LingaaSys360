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

test('cancel restores saved transport metadata and clears privately entered credentials', () => {
  const f = mount(true);
  const input = (value) =>
    find(f.render(), (n) => n.type === 'input' && n.props.value === value);
  input('smtp.example.invalid').props.onChange({
    target: { value: 'edited.invalid' },
  });
  const auth = find(
    f.render(),
    (n) => n.type === 'input' && n.props.maxLength === 320,
  );
  auth.props.onChange({ target: { value: 'SYNTHETIC_USER' } });
  find(
    f.render(),
    (n) => n.type === 'input' && n.props.type === 'password',
  ).props.onChange({ target: { value: 'SYNTHETIC_SECRET' } });
  const cancel = find(
    f.render(),
    (n) => n.type === 'button' && n.props.children === 'Cancel email edits',
  );
  assert.ok(cancel);
  cancel.props.onClick();
  assert.ok(input('smtp.example.invalid'));
  assert.equal(
    find(f.render(), (n) => n.type === 'input' && n.props.type === 'password')
      .props.value,
    '',
  );
  assert.equal(
    find(f.render(), (n) => n.type === 'input' && n.props.maxLength === 320)
      .props.value,
    '',
  );
  assert.deepEqual(f.calls, []);
});

test('disabling SMTP authentication clears hidden credential draft values', () => {
  const f = mount(true);
  find(
    f.render(),
    (n) => n.type === 'input' && n.props.maxLength === 320,
  ).props.onChange({ target: { value: 'SYNTHETIC_USER' } });
  find(
    f.render(),
    (n) => n.type === 'input' && n.props.type === 'password',
  ).props.onChange({ target: { value: 'SYNTHETIC_SECRET' } });
  const toggle = () =>
    find(
      f.render(),
      (n) =>
        n.type === 'input' &&
        n.props.type === 'checkbox' &&
        n.props.checked === true,
    );
  toggle().props.onChange({ target: { checked: false } });
  find(
    f.render(),
    (n) => n.type === 'input' && n.props.type === 'checkbox',
  ).props.onChange({ target: { checked: true } });
  assert.equal(
    find(f.render(), (n) => n.type === 'input' && n.props.type === 'password')
      .props.value,
    '',
  );
  assert.equal(
    find(f.render(), (n) => n.type === 'input' && n.props.maxLength === 320)
      .props.value,
    '',
  );
});

test('new validation failure clears an earlier successful save message', async () => {
  const f = mount(true, () => true);
  find(
    f.render(),
    (n) => n.type === 'input' && n.props.maxLength === 320,
  ).props.onChange({ target: { value: 'SYNTHETIC_USER' } });
  await f.render().props.onSubmit({ preventDefault() {} });
  assert.ok(find(f.render(), (n) => n.props.role === 'status'));
  find(
    f.render(),
    (n) => n.type === 'input' && n.props.value === 'smtp.example.invalid',
  ).props.onChange({ target: { value: '' } });
  await f.render().props.onSubmit({ preventDefault() {} });
  assert.ok(find(f.render(), (n) => n.props.role === 'alert'));
  assert.equal(
    find(f.render(), (n) => n.props.role === 'status'),
    null,
  );
});

test('read-only SMTP configuration includes a clear permission explanation', () => {
  const f = mount(false);
  assert.match(JSON.stringify(f.render()), /view-only access/);
  assert.equal(
    find(f.render(), (n) => n.type === 'fieldset').props.disabled,
    true,
  );
});
