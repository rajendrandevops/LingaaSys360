import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { URL, URLSearchParams } from 'node:url';
import { runInNewContext } from 'node:vm';
import ts from 'typescript';

const source = readFileSync(
  new URL('../src/components/AdministrationPage.tsx', import.meta.url),
  'utf8',
);
const compiled = ts.transpileModule(source, {
  compilerOptions: {
    module: ts.ModuleKind.CommonJS,
    target: ts.ScriptTarget.ES2022,
    jsx: ts.JsxEmit.ReactJSX,
  },
}).outputText;
const user = {
  id: 'synthetic-user',
  username: 'fixture.operator',
  display_name: 'Synthetic Operator',
  roles: [],
};
const jsx = (type, props) => ({ type, props: props ?? {} });
function descendants(tree) {
  if (Array.isArray(tree)) return tree.flatMap(descendants);
  if (!tree || typeof tree !== 'object') return [];
  return [tree, ...descendants(tree.props?.children)];
}
function text(tree) {
  if (Array.isArray(tree)) return tree.map(text).join('');
  if (tree == null || typeof tree === 'boolean') return '';
  return typeof tree === 'object' ? text(tree.props?.children) : String(tree);
}
function render(kind) {
  let state = 0;
  const exports = {};
  runInNewContext(compiled, {
    exports,
    URLSearchParams,
    window: { location: { hash: '#/user-management' } },
    require(name) {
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

      if (name === 'react')
        return {
          useState(initial) {
            // The existing dialog state follows the artifact-error state.
            return [
              state++ === 9 ? (kind ? { kind, user } : null) : initial,
              () => {},
            ];
          },
          useRef: () => ({ current: null }),
          useEffect() {},
          useMemo: (factory) => factory(),
        };
      if (name === 'react/jsx-runtime')
        return { jsx, jsxs: jsx, Fragment: 'fragment' };
      if (name === '../navigation')
        return { pages: { 'user-management': { label: 'Users' } } };
      if (name === '../lib/routes') return { accountSection: () => 'profile' };
      if (name === '../lib/api/client') return { api: {} };
      if (name === '../lib/date-time') return { formatIstTimestamp: () => '' };
      if (name === '../lib/password-policy')
        return {
          passwordRequirements: () => 'Synthetic password requirements',
        };
      if (name === './Toast') return { useToast: () => () => {} };
      if (
        [
          './PasskeySecurity',
          './SearchInput',
          './AgentInventory',
          './Skeleton',
        ].includes(name)
      )
        return { default: () => null };
      throw new Error(`Unexpected import: ${name}`);
    },
  });
  return exports.default({
    page: 'user-management',
    currentUser: null,
    headingRef: null,
  });
}

for (const [kind, title, described] of [
  ['create', 'Create Administrative User', false],
  ['edit', 'Edit Synthetic Operator', false],
  ['departments', 'Department access for Synthetic Operator', true],
  ['reset', 'Reset Synthetic Operator’s password', true],
  ['activity', 'Synthetic Operator account activity', false],
  ['delete', 'Delete account?', true],
  ['reset2fa', 'Reset two-factor authentication?', true],
  ['disable2fa', 'Disable enrolled factor?', true],
  ['forcepassword', 'Force password change?', true],
]) {
  test(`${kind} dialog references its visible title and appropriate description`, () => {
    const nodes = descendants(render(kind));
    const dialog = nodes.find((node) => node.type === 'dialog');
    const titles = nodes.filter(
      (node) => node.props.id === dialog.props['aria-labelledby'],
    );
    assert.equal(titles.length, 1);
    assert.equal(titles[0].type, 'h2');
    assert.equal(text(titles[0]), title);
    assert.equal(dialog.props['aria-label'], undefined);
    if (described) {
      const description = nodes.find(
        (node) => node.props.id === dialog.props['aria-describedby'],
      );
      assert.ok(description);
      assert.equal(description.type, 'p');
      assert.match(text(description), /sessions|MFA/);
    } else {
      assert.equal(dialog.props['aria-describedby'], undefined);
    }
    const dismissal = descendants(dialog).find(
      (node) =>
        node.type === 'button' && ['Close', 'Cancel'].includes(text(node)),
    );
    assert.ok(dismissal, 'dismissal control retains a visible accessible name');
  });
}

test('closed dialog does not reference a missing description', () => {
  const dialog = descendants(render(null)).find(
    (node) => node.type === 'dialog',
  );
  assert.equal(dialog.props['aria-describedby'], undefined);
});
