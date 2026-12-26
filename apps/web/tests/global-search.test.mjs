import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { URL } from 'node:url';
import { runInNewContext } from 'node:vm';
import ts from 'typescript';

function fixture() {
  let focused;
  const body = {};
  const input = {
    focus: () => (focused = input),
    blur: () => (focused = body),
  };
  const links = [0, 1, 2].map((id) => {
    const link = {
      id,
      focus: () => (focused = link),
      click: () => {
        link.clicked = true;
      },
    };
    return link;
  });
  const root = {
    querySelector: () => input,
    querySelectorAll: () => links,
  };
  let index = 0;
  const changes = [];
  const exports = {};
  const jsx = (type, props) => ({ type, props });
  const source = readFileSync(
    new URL('../src/components/GlobalSearch.tsx', import.meta.url),
    'utf8',
  );
  const output = ts.transpileModule(source, {
    compilerOptions: {
      module: ts.ModuleKind.CommonJS,
      jsx: ts.JsxEmit.ReactJSX,
      target: ts.ScriptTarget.ES2022,
    },
  }).outputText;
  runInNewContext(output, {
    exports,
    document: {
      get activeElement() {
        return focused;
      },
    },
    require(name) {
      if (name === 'react')
        return {
          useEffect() {},
          useRef: () => ({ current: root }),
          useState(initial) {
            const slot = index++;
            return [
              slot === 0
                ? 'synthetic'
                : slot === 1
                  ? true
                  : slot === 2
                    ? [
                        {
                          id: 'synthetic',
                          kind: 'Employee',
                          title: 'Synthetic',
                          subtitle: 'Synthetic',
                          href: '#/employees/synthetic',
                        },
                      ]
                    : initial,
              (value) => changes.push([slot, value]),
            ];
          },
        };
      if (name === 'react/jsx-runtime') return { jsx, jsxs: jsx };
      if (name === './SearchInput') return { default: 'input' };
      if (name === '../lib/api/client') return { hasAccessToken: () => true };
      if (name === '../lib/routes') return {};
      if (name === '../lib/workspace-navigation')
        return { isLoopbackSearch: () => false };
      throw new Error(`Unexpected dependency ${name}`);
    },
  });
  const tree = exports.default({ can: () => true });
  input.focus();
  return {
    tree,
    root,
    input,
    links,
    changes,
    focused: () => focused,
    key(key, target = input, extra = {}) {
      let prevented = false;
      tree.props.onKeyDown({
        key,
        target,
        currentTarget: root,
        nativeEvent: { isComposing: false },
        preventDefault() {
          prevented = true;
        },
        stopPropagation() {},
        ...extra,
      });
      return prevented;
    },
  };
}

test('Escape closes suggestions while preserving input focus', () => {
  const f = fixture();
  f.key('Escape');
  assert.ok(f.changes.some(([slot, value]) => slot === 1 && value === false));
  assert.equal(f.focused(), f.input);
});

test('Arrow keys focus and wrap the native result anchors', () => {
  const f = fixture();
  assert.equal(f.key('ArrowDown'), true);
  assert.equal(f.focused(), f.links[0]);
  f.key('ArrowDown', f.links[0]);
  assert.equal(f.focused(), f.links[1]);
  f.key('ArrowUp', f.links[1]);
  assert.equal(f.focused(), f.links[0]);
  f.key('ArrowUp', f.links[0]);
  assert.equal(f.focused(), f.links[2]);
});

test('Enter from the input activates only the first result', () => {
  const f = fixture();
  assert.equal(f.key('Enter'), true);
  assert.equal(f.links[0].clicked, true);
  assert.ok(f.links.slice(1).every((link) => !link.clicked));
});

test('Enter on a result and Tab retain native browser behavior', () => {
  const f = fixture();
  assert.equal(f.key('Enter', f.links[1]), false);
  assert.equal(f.key('Tab'), false);
  assert.ok(f.links.every((link) => !link.clicked));
});

test('Escape from a result restores the input before closing suggestions', () => {
  const f = fixture();
  f.links[1].focus();
  assert.equal(f.key('Escape', f.links[1]), true);
  assert.equal(f.focused(), f.input);
  assert.ok(f.changes.some(([slot, value]) => slot === 1 && value === false));
});

test('IME composition and modified keys are not intercepted', () => {
  const f = fixture();
  assert.equal(
    f.key('Enter', f.input, { nativeEvent: { isComposing: true } }),
    false,
  );
  assert.equal(f.key('ArrowDown', f.input, { altKey: true }), false);
  assert.equal(f.key('ArrowUp', f.input, { ctrlKey: true }), false);
  assert.equal(f.key('Escape', f.input, { metaKey: true }), false);
  assert.equal(f.focused(), f.input);
  assert.equal(f.changes.length, 0);
});

test('selecting a same-route result restores focus before removing its anchor', () => {
  const f = fixture();
  function find(value) {
    if (Array.isArray(value)) return value.map(find).find(Boolean);
    if (!value || typeof value !== 'object') return null;
    return value.type === 'a' ? value : find(value.props?.children);
  }
  const link = find(f.tree);
  assert.ok(link);
  f.links[0].focus();
  link.props.onClick({ currentTarget: { closest: () => f.root } });
  assert.equal(f.focused(), f.input);
  assert.ok(f.changes.some(([slot, value]) => slot === 0 && value === ''));
});
