import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { URL, URLSearchParams } from 'node:url';
import { runInNewContext } from 'node:vm';
import ts from 'typescript';

const jsx = (type, props) => ({ type, props: props ?? {} });
function nodes(tree) {
  if (Array.isArray(tree)) return tree.flatMap(nodes);
  if (!tree || typeof tree !== 'object') return [];
  return [tree, ...nodes(tree.props?.children)];
}
function text(tree) {
  if (Array.isArray(tree)) return tree.map(text).join('');
  if (tree == null || typeof tree === 'boolean') return '';
  return typeof tree === 'object' ? text(tree.props?.children) : String(tree);
}
const person = {
  id: 'fixture',
  username: 'synthetic',
  display_name: 'Synthetic target',
  email: null,
  roles: ['Operator'],
  account_status: 'active',
  two_factor_required: true,
};
function render(component, root) {
  const source = readFileSync(
    new URL(`../src/components/${component}.tsx`, import.meta.url),
    'utf8',
  );
  const compiled = ts.transpileModule(source, {
    compilerOptions: {
      module: ts.ModuleKind.CommonJS,
      target: ts.ScriptTarget.ES2022,
      jsx: ts.JsxEmit.ReactJSX,
    },
  }).outputText;
  let state = 0;
  const exports = {};
  runInNewContext(compiled, {
    exports,
    URLSearchParams,
    window: { location: { hash: '#/user-management' } },
    require(name) {
      if (name === 'react/jsx-runtime')
        return { jsx, jsxs: jsx, Fragment: 'fragment' };
      if (name === 'react')
        return {
          useState(initial) {
            const index = state++;
            if (index === 10) return [false, () => {}];
            if (index === 0)
              return [
                component === 'AdministrationPage'
                  ? [person]
                  : {
                      items: [
                        {
                          id: 'role',
                          name: 'Custom',
                          permission_keys: [],
                          built_in: false,
                          user_count: 0,
                        },
                      ],
                      columns: ['name'],
                      total: 1,
                      page: 1,
                      page_size: 20,
                    },
                () => {},
              ];
            return [initial, () => {}];
          },
          useEffect() {},
          useMemo: (f) => f(),
          useRef: () => ({ current: null }),
        };
      if (name === '../navigation')
        return {
          pages: {
            'user-management': { label: 'Users', description: 'Directory' },
          },
        };
      if (name === '../lib/tabs') return { useTabs: () => ({}) };
      if (name === '../lib/routes') return { accountSection: () => 'profile' };
      if (name === '../lib/date-time') return { formatIstTimestamp: () => '' };
      if (name === './Toast') return { useToast: () => () => {} };
      return {};
    },
  });
  return nodes(
    exports.default({
      page: 'user-management',
      section: 'roles',
      headingRef: null,
      currentUser: {
        ...person,
        is_super_admin: root,
        roles: ['Super Admin'],
        permissions: [
          'users:view',
          'users:edit',
          'users:delete',
          'users:administer',
          'roles:create',
          'roles:edit',
          'roles:delete',
        ],
      },
    }),
  );
}
for (const root of [false, true]) {
  test(`Users sensitive controls follow server root flag ${root}, not Super Admin label`, () => {
    const tree = render('AdministrationPage', root);
    for (const name of [
      'View / Edit',
      'Disable',
      'Reset Password',
      'Reset 2FA',
      'Force Password Change',
      'Disable factor',
      'Delete',
    ]) {
      assert.equal(
        tree.some((n) => n.type === 'button' && text(n) === name),
        root,
        name,
      );
    }
    assert.equal(
      tree.some(
        (n) => n.type === 'details' && n.props.className === 'ops-action-menu',
      ),
      root,
    );
  });
  test(`Shared-role controls follow server root flag ${root}`, () => {
    const tree = render('GovernancePage', root);
    for (const name of ['Create Role', 'Edit Role', 'Delete Role']) {
      assert.equal(
        tree.some((n) => n.type === 'button' && text(n) === name),
        root,
        name,
      );
    }
  });
}
