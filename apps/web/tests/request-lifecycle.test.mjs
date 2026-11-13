import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { runInNewContext } from 'node:vm';
import ts from 'typescript';

const {
  URL,
  URLSearchParams,
  AbortController,
  DOMException,
  Headers,
  FormData,
  Event,
  EventTarget,
  console,
} = globalThis;

const flush = async () => {
  for (let i = 0; i < 12; i++) await Promise.resolve();
};
function clock() {
  let now = 0,
    id = 0;
  const timers = new Map();
  return {
    setTimeout(fn, delay = 0) {
      const key = ++id;
      timers.set(key, { fn, at: now + delay });
      return key;
    },
    clearTimeout(key) {
      timers.delete(key);
    },
    advance(ms) {
      const until = now + ms;
      for (;;) {
        const next = [...timers]
          .filter(([, t]) => t.at <= until)
          .sort((a, b) => a[1].at - b[1].at)[0];
        if (!next) break;
        timers.delete(next[0]);
        now = next[1].at;
        next[1].fn();
      }
      now = until;
    },
    get size() {
      return timers.size;
    },
  };
}
function load(file, globals = {}) {
  const source = readFileSync(
    new URL('../src/' + file, import.meta.url),
    'utf8',
  ).replaceAll('import.meta.env', '({DEV:false})');
  const output = ts.transpileModule(source, {
    compilerOptions: {
      target: ts.ScriptTarget.ES2022,
      module: ts.ModuleKind.CommonJS,
    },
  }).outputText;
  const exports = {};
  runInNewContext(output, {
    exports,
    AbortController,
    DOMException,
    Headers,
    FormData,
    URL,
    URLSearchParams,
    console,
    ...globals,
  });
  return exports;
}
function client(fetcher) {
  const time = clock(),
    calls = [],
    storage = new Map();
  const errors = load('lib/api/errors.ts');
  const api = load('lib/api/client.ts', {
    setTimeout: time.setTimeout,
    clearTimeout: time.clearTimeout,
    window: {
      location: { origin: 'http://synthetic.test' },
      sessionStorage: {
        getItem: (k) => storage.get(k),
        removeItem: (k) => storage.delete(k),
        setItem: (k, v) => storage.set(k, v),
      },
    },
    require: (n) =>
      n === './errors' ? errors : { challengeExpired: () => false },
    fetch: (url, init) => {
      calls.push({ url, init });
      return fetcher(url, init);
    },
  });
  return { time, calls, ...api };
}
const response = (data = {}, status = 200) => ({
  ok: status < 400,
  status,
  json: async () =>
    status < 400
      ? { data }
      : { error: { code: 'http_' + status, message: 'Synthetic failure' } },
});

test('reviewed read preserves successful envelope, cookies and no-store; releases deadline', async () => {
  const c = client(async () => response({ items: [] }));
  assert.deepEqual(JSON.parse(JSON.stringify(await c.api.deviceDirectory())), {
    items: [],
  });
  assert.equal(c.time.size, 0);
  assert.equal(c.calls.length, 1);
  assert.equal(c.calls[0].init.credentials, 'include');
  assert.equal(c.calls[0].init.cache, 'no-store');
});
test('hanging reviewed read times out at its deadline and aborts once', async () => {
  const c = client(() => new Promise(() => {}));
  const p = assert.rejects(
    c.api.monitoringSummary(),
    (e) => e.code === 'request_timeout' && e.status === 0,
  );
  c.time.advance(c.READ_TIMEOUT_MS);
  await p;
  assert.equal(c.calls.length, 1);
  assert.equal(c.calls[0].init.signal.aborted, true);
  assert.equal(c.time.size, 0);
});
test('deadline includes stalled JSON body, not only response headers', async () => {
  const c = client(async () => ({
    ok: true,
    status: 200,
    json: () => new Promise(() => {}),
  }));
  const pending = c.api.deviceDirectory();
  await flush();
  const p = assert.rejects(pending, (e) => e.code === 'request_timeout');
  c.time.advance(c.READ_TIMEOUT_MS);
  await p;
});
test('caller cancellation aborts the transport and is not an HTTP/offline error', async () => {
  const c = client(() => new Promise(() => {})),
    owner = new AbortController();
  const p = assert.rejects(
    c.api.deviceDirectory({}, owner.signal),
    (e) => e.name === 'AbortError',
  );
  owner.abort();
  await p;
  assert.equal(c.calls[0].init.signal.aborted, true);
  assert.equal(c.time.size, 0);
});
test('pre-cancelled owner makes no request and leaves no timer', async () => {
  const c = client(() => assert.fail('fetch must not run')),
    owner = new AbortController();
  owner.abort();
  await assert.rejects(
    c.api.deviceDirectory({}, owner.signal),
    (e) => e.name === 'AbortError',
  );
  assert.equal(c.calls.length, 0);
  assert.equal(c.time.size, 0);
});
for (const status of [401, 403, 429, 500, 503])
  test(`read retains HTTP ${status} and never retries`, async () => {
    const c = client(async () => response({}, status));
    await assert.rejects(
      c.api.monitoringSummary(),
      (e) => e.status === status && e.code === 'http_' + status,
    );
    c.time.advance(120000);
    assert.equal(c.calls.length, 1);
    assert.equal(c.time.size, 0);
  });
test('network failure remains service_unavailable without transport retry', async () => {
  const c = client(async () => {
    throw new TypeError('Synthetic offline');
  });
  await assert.rejects(
    c.api.deviceDirectory(),
    (e) => e.code === 'service_unavailable',
  );
  assert.equal(c.calls.length, 1);
});
test('mutation and authentication calls retain original unbounded transport; no automatic replay', async () => {
  const c = client(() => new Promise(() => {}));
  void c.api.assignDevice('device', { employee_id: 'synthetic' });
  void c.api.login({ username: 'fixture', password: 'synthetic' });
  assert.equal(c.time.size, 0);
  c.time.advance(120000);
  assert.equal(c.calls.length, 2);
  assert.ok(c.calls.every((c) => !c.init.signal));
});
test('late noncooperative response cannot resolve a timed-out read', async () => {
  let finish;
  const c = client(
    () =>
      new Promise((resolve) => {
        finish = resolve;
      }),
  );
  const pending = c.api.deviceDirectory();
  const p = assert.rejects(pending, (e) => e.code === 'request_timeout');
  c.time.advance(c.READ_TIMEOUT_MS);
  await p;
  finish(response({ items: ['stale'] }));
  await flush();
  assert.equal(c.calls.length, 1);
});
function pollFixture() {
  const time = clock(),
    doc = new EventTarget();
  doc.visibilityState = 'visible';
  const { pollRead } = load('lib/read-polling.ts', {
    window: time,
    document: doc,
  });
  const requests = [],
    values = [],
    errors = [];
  let settled = 0;
  const dispose = pollRead({
    load: (signal) =>
      new Promise((resolve, reject) =>
        requests.push({ signal, resolve, reject }),
      ),
    onStart() {},
    onValue: (v) => values.push(v),
    onError: (e) => {
      errors.push(e);
      return e !== 'terminal';
    },
    onSettled: () => settled++,
  });
  const visibility = (value) => {
    doc.visibilityState = value;
    doc.dispatchEvent(new Event('visibilitychange'));
  };
  return {
    time,
    requests,
    values,
    errors,
    dispose,
    visibility,
    get settled() {
      return settled;
    },
  };
}
test('polling is completion-based: a slow read cannot overlap', async () => {
  const f = pollFixture();
  f.time.advance(0);
  f.time.advance(90000);
  assert.equal(f.requests.length, 1);
  f.requests[0].resolve('first');
  await flush();
  f.time.advance(29999);
  assert.equal(f.requests.length, 1);
  f.time.advance(1);
  assert.equal(f.requests.length, 2);
  f.dispose();
});
test('dispose aborts the owned read and rejects late UI writes', async () => {
  const f = pollFixture();
  f.time.advance(0);
  f.dispose();
  assert.equal(f.requests[0].signal.aborted, true);
  f.requests[0].resolve('stale');
  await flush();
  assert.deepEqual(f.values, []);
  assert.equal(f.time.size, 0);
  assert.equal(f.settled, 0);
});
test('hidden aborts and pauses; visible waits for old read settlement then resumes once', async () => {
  const f = pollFixture();
  f.time.advance(0);
  f.visibility('hidden');
  assert.equal(f.requests[0].signal.aborted, true);
  f.time.advance(90000);
  assert.equal(f.requests.length, 1);
  f.visibility('visible');
  f.requests[0].resolve('stale');
  await flush();
  f.time.advance(0);
  assert.equal(f.requests.length, 2);
  assert.deepEqual(f.values, []);
  f.dispose();
});
test('ordinary failures use the next interval; terminal errors require explicit new owner', async () => {
  const f = pollFixture();
  f.time.advance(0);
  f.requests[0].reject('offline');
  await flush();
  f.time.advance(30000);
  assert.equal(f.requests.length, 2);
  f.requests[1].reject('terminal');
  await flush();
  f.time.advance(90000);
  f.visibility('hidden');
  f.visibility('visible');
  f.time.advance(0);
  assert.equal(f.requests.length, 2);
  f.dispose();
});
test('StrictMode-style setup/cleanup before first task sends only one read', () => {
  const f = pollFixture();
  f.dispose();
  f.time.advance(0);
  assert.equal(f.requests.length, 0);
  const g = pollFixture();
  g.time.advance(0);
  assert.equal(g.requests.length, 1);
  g.dispose();
});

test('slow successful read completes below deadline without abort or replay', async () => {
  const c = client(
    () =>
      new Promise((resolve) =>
        c.time.setTimeout(() => resolve(response({ items: [] })), 5000),
      ),
  );
  const pending = c.api.deviceDirectory();
  c.time.advance(4999);
  assert.equal(c.calls[0].init.signal.aborted, false);
  c.time.advance(1);
  await pending;
  assert.equal(c.time.size, 0);
  assert.equal(c.calls.length, 1);
});

test('existing signal-owned monitoring reads preserve deliberate AbortError', async () => {
  const c = client(
    (_url, init) =>
      new Promise((_resolve, reject) => {
        init.signal.addEventListener(
          'abort',
          () => reject(new DOMException('Cancelled', 'AbortError')),
          { once: true },
        );
      }),
  );
  const owner = new AbortController();
  const pending = assert.rejects(
    c.monitoringTransport.json('/monitoring/capabilities', {
      signal: owner.signal,
    }),
    (e) => e.name === 'AbortError',
  );
  owner.abort();
  await pending;
  assert.equal(c.calls.length, 1);
});
