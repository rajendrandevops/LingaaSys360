import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { URL } from 'node:url';
import { runInNewContext } from 'node:vm';
import ts from 'typescript';

function fixture() {
  const states = [];
  const timers = new Map();
  let cursor = 0;
  let cleanup;
  let effect;
  let timerId = 0;
  const exports = {};
  const jsx = (type, props) => ({ type, props });
  const source = readFileSync(
    new URL('../src/components/Toast.tsx', import.meta.url),
    'utf8',
  );
  runInNewContext(
    ts.transpileModule(source, {
      compilerOptions: {
        module: ts.ModuleKind.CommonJS,
        jsx: ts.JsxEmit.ReactJSX,
        target: ts.ScriptTarget.ES2022,
      },
    }).outputText,
    {
      exports,
      window: {
        setTimeout(callback, delay) {
          timers.set(++timerId, { callback, delay });
          return timerId;
        },
        clearTimeout: (id) => timers.delete(id),
      },
      require(name) {
        if (name === './toast.css') return {};
        if (name === 'react/jsx-runtime') return { jsx, jsxs: jsx };
        if (name === 'react')
          return {
            createContext: () => ({ Provider: 'provider' }),
            useContext: () => null,
            useCallback: (fn) => fn,
            useState(initial) {
              const slot = cursor++;
              if (!(slot in states)) states[slot] = initial;
              return [
                states[slot],
                (next) => {
                  states[slot] =
                    typeof next === 'function' ? next(states[slot]) : next;
                },
              ];
            },
            useEffect: (fn) => (effect = fn),
          };
        throw Error(`Unexpected dependency: ${name}`);
      },
    },
  );
  function render() {
    cleanup?.();
    cursor = 0;
    const tree = exports.ToastProvider({ children: null });
    cleanup = effect();
    return { notify: tree.props.value.notify, stack: tree.props.children[1] };
  }
  return { render, timers, unmount: () => cleanup?.() };
}

test('focused notifications pause expiry and resume after focus leaves the stack', () => {
  const f = fixture();
  f.render().notify('Synthetic notice');
  let view = f.render();
  assert.equal(f.timers.size, 1);
  view.stack.props.onFocusCapture();
  view = f.render();
  assert.equal(f.timers.size, 0);
  view.stack.props.onBlurCapture({
    currentTarget: { contains: () => true },
    relatedTarget: {},
  });
  view = f.render();
  assert.equal(f.timers.size, 0);
  view.stack.props.onBlurCapture({
    currentTarget: { contains: () => false },
    relatedTarget: null,
  });
  f.render();
  assert.equal(f.timers.size, 1);
  const timer = [...f.timers.values()][0];
  assert.equal(timer.delay, 4500);
  timer.callback();
  assert.equal(f.render().stack.props.children.length, 0);
});

test('hover pauses expiry and unmount clears scheduled callbacks', () => {
  const f = fixture();
  f.render().notify('Synthetic notice');
  let view = f.render();
  view.stack.props.onMouseEnter();
  view = f.render();
  assert.equal(f.timers.size, 0);
  view.stack.props.onMouseLeave();
  f.render();
  assert.equal(f.timers.size, 1);
  f.unmount();
  assert.equal(f.timers.size, 0);
});

test('manual dismissal of the last paused notice does not suspend future notices', () => {
  const f = fixture();
  f.render().notify('Synthetic notice');
  let view = f.render();
  view.stack.props.onMouseEnter();
  view = f.render();
  view.stack.props.children[0].props.children[2].props.onClick();
  view = f.render();
  view.notify('Another synthetic notice', 'error');
  view = f.render();
  assert.equal(f.timers.size, 1);
  assert.equal(view.stack.props.children[0].props.role, 'alert');
  assert.equal(view.stack.props.role, 'region');
});

test('notification bounds and native dismiss controls remain intact', () => {
  const f = fixture();
  const { notify } = f.render();
  for (let i = 0; i < 4; i++) notify(`Synthetic ${i}`);
  const view = f.render();
  assert.equal(view.stack.props.children.length, 3);
  for (const notice of view.stack.props.children) {
    assert.equal(notice.props.role, 'status');
    const dismiss = notice.props.children[2];
    assert.equal(dismiss.type, 'button');
    assert.equal(dismiss.props.type, 'button');
    assert.equal(dismiss.props['aria-label'], 'Dismiss notification');
  }
});
