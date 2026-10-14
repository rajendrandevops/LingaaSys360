import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { URL } from 'node:url';
import { runInNewContext } from 'node:vm';
import ts from 'typescript';

function harness() {
  let now = 1_000_000;
  let next = 0;
  let remaining = 5;
  const timers = new Map();
  const listeners = new Map();
  const calls = [];
  const messages = [];
  let channel;
  const registerChannel = (value) => {
    channel = value;
  };
  let logout = 0;
  let cleared = 0;
  class ApiError extends Error {
    constructor(status) {
      super();
      this.status = status;
    }
  }
  const metadata = async (kind) => {
    calls.push(kind);
    if (remaining <= 0) throw new ApiError(401);
    return { timeout_seconds: 300, remaining_seconds: remaining };
  };
  const window = {
    sessionStorage: { setItem() {} },
    setTimeout: (fn, delay) => {
      const id = ++next;
      timers.set(id, { fn, at: now + delay });
      return id;
    },
    clearTimeout: (id) => timers.delete(id),
    setInterval: (fn, delay) => {
      const id = ++next;
      timers.set(id, { fn, at: now + delay, interval: delay });
      return id;
    },
    clearInterval: (id) => timers.delete(id),
    addEventListener: (name, fn) => listeners.set(name, fn),
    removeEventListener: (name) => listeners.delete(name),
  };
  const source = readFileSync(
    new URL('../src/lib/session.ts', import.meta.url),
    'utf8',
  );
  const { outputText } = ts.transpileModule(source, {
    compilerOptions: {
      module: ts.ModuleKind.CommonJS,
      target: ts.ScriptTarget.ES2022,
    },
  });
  const exports = {};
  runInNewContext(outputText, {
    exports,
    window,
    Date: class extends Date {
      static now() {
        return now;
      }
    },
    BroadcastChannel: class {
      constructor() {
        registerChannel(this);
      }
      postMessage(message) {
        messages.push(message);
      }
      close() {
        this.closed = true;
      }
    },
    require: () => ({
      api: {
        session: () => metadata('inspect'),
        activity: () => metadata('activity'),
      },
      ApiError,
      clearAccessToken: () => cleared++,
    }),
  });
  const stop = exports.watchSession(() => logout++);
  const flush = async () => {
    for (let i = 0; i < 5; i++) await Promise.resolve();
  };
  return {
    calls,
    timers,
    messages,
    listeners,
    stop,
    flush,
    remaining: (seconds) => {
      remaining = seconds;
    },
    emit: (event, trusted = true) =>
      listeners.get(event)?.({ isTrusted: trusted }),
    remote: (data) => channel.onmessage({ data }),
    get cleared() {
      return cleared;
    },
    get logout() {
      return logout;
    },
    get closed() {
      return channel.closed;
    },
    advance: async (ms) => {
      const end = now + ms;
      while (true) {
        const entry = [...timers]
          .filter(([, t]) => t.at <= end)
          .sort((a, b) => a[1].at - b[1].at)[0];
        if (!entry) break;
        const [id, timer] = entry;
        now = timer.at;
        if (timer.interval) timer.at += timer.interval;
        else timers.delete(id);
        timer.fn();
        await flush();
      }
      now = end;
      await flush();
    },
  };
}

test('restoration uses remaining server lifetime and does not grant a new five minutes', async () => {
  const h = harness();
  await h.flush();
  assert.equal(h.calls.join(','), 'inspect');
  await h.advance(4999);
  assert.equal(h.calls.length, 1);
  h.remaining(0);
  await h.advance(1);
  assert.equal(h.calls.join(','), 'inspect,inspect');
  assert.equal(h.calls.includes('activity'), false);
  h.stop();
});

test('polling, focus and synthetic events never renew idle lifetime', async () => {
  const h = harness();
  h.remaining(300);
  await h.flush();
  h.emit('focus');
  h.emit('pointerdown', false);
  await h.advance(30_000);
  assert.equal(h.calls.includes('activity'), false);
  h.stop();
});

test('trusted gestures renew once, throttle bursts and clean up timers and listeners', async () => {
  const h = harness();
  h.remaining(300);
  await h.flush();
  h.emit('keydown');
  await h.flush();
  h.emit('pointerdown');
  h.emit('touchstart');
  assert.equal(h.calls.filter((x) => x === 'activity').length, 1);
  await h.advance(1000);
  assert.equal(h.calls.filter((x) => x === 'activity').length, 2);
  assert.equal(h.messages.join(','), 'activity,activity');
  h.stop();
  assert.equal(h.timers.size, 0);
  assert.equal(h.listeners.size, 0);
  assert.equal(h.closed, true);
});

test('cross-tab activity only inspects server state; remote logout clears local authentication', async () => {
  const h = harness();
  await h.flush();
  h.remote('activity');
  await h.flush();
  assert.equal(h.calls.join(','), 'inspect,inspect');
  h.remote('logout');
  assert.equal(h.logout, 1);
  assert.equal(h.cleared, 1);
  h.stop();
});

test('policy broadcasts resynchronize deadlines without pretending there was user activity', async () => {
  const h = harness();
  await h.flush();
  h.listeners.get('lingaasys-session-change')({ detail: 'policy' });
  await h.flush();
  assert.equal(h.messages.join(','), 'policy');
  assert.equal(h.calls.join(','), 'inspect,inspect');
  h.stop();
});

test('logout clears the cache even if earlier hydration finishes later', async () => {
  let release;
  const records = new Promise((resolve) => {
    release = resolve;
  });
  const exports = {};
  const source = readFileSync(
    new URL('../src/data/operational.ts', import.meta.url),
    'utf8',
  );
  const { outputText } = ts.transpileModule(source, {
    compilerOptions: {
      module: ts.ModuleKind.CommonJS,
      target: ts.ScriptTarget.ES2022,
    },
  });
  runInNewContext(outputText, {
    exports,
    require: () => ({
      api: {
        departments: () => records,
        devices: async () => [],
        employees: async () => [
          {
            id: 'synthetic-employee',
            employee_code: 'SYN-001',
            display_name: 'Synthetic Employee',
            department_id: 'synthetic-department',
          },
        ],
      },
    }),
  });
  const hydration = exports.hydrateOperationalData([], true);
  exports.clearOperationalData();
  release([
    { id: 'synthetic-department', name: 'Synthetic', status: 'active' },
  ]);
  await hydration;
  assert.equal(exports.getOperationalDepartments().length, 0);
  assert.equal(exports.getManagedDevices().length, 0);
  assert.equal(exports.getOperationalEmployees().length, 0);
});
