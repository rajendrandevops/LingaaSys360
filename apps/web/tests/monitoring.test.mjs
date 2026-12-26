import { brandingModule } from './branding-fixture.mjs';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import test from 'node:test';
import { runInNewContext } from 'node:vm';
import ts from 'typescript';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';

const require = createRequire(import.meta.url);
const {
  URL,
  URLSearchParams,
  Headers,
  FormData,
  DOMException,
  Blob,
  Response,
  setTimeout,
} = globalThis;
function load(file, dependencies = {}, globals = {}) {
  const source = readFileSync(
    new URL(file, import.meta.url),
    'utf8',
  ).replaceAll('import.meta.env', '({ DEV: false })');
  const { outputText } = ts.transpileModule(source, {
    compilerOptions: {
      module: ts.ModuleKind.CommonJS,
      target: ts.ScriptTarget.ES2022,
      jsx: ts.JsxEmit.ReactJSX,
    },
  });
  const exports = {};
  runInNewContext(outputText, {
    exports,
    require: (name) => {
      if (name === '../lib/branding' || name === './lib/branding')
        return brandingModule;
      if (name.endsWith('.css')) return {};
      if (name in dependencies) return dependencies[name];
      if (name === 'react' || name === 'react/jsx-runtime')
        return require(name);
      throw new Error(`Unmocked dependency: ${name}`);
    },
    Date,
    Headers,
    FormData,
    URL,
    URLSearchParams,
    DOMException,
    Blob,
    ...globals,
  });
  return exports;
}
function fixture() {
  const calls = [],
    replies = [];
  let now = Date.now();
  const storage = new Map();
  const apiErrorHelpers = load('../src/lib/api/errors.ts');
  const client = load(
    '../src/lib/api/client.ts',
    {
      '../authentication': { challengeExpired: () => false },
      './errors': apiErrorHelpers,
    },
    {
      window: {
        sessionStorage: {
          getItem: (k) => storage.get(k),
          setItem: (k, v) => storage.set(k, v),
          removeItem: (k) => storage.delete(k),
        },
      },
      fetch: async (url, init) => {
        calls.push({ path: url.replace('/api/v1', ''), init });
        const reply = replies.shift();
        assert.ok(reply, 'network calls require an explicit isolated reply');
        return typeof reply === 'function' ? reply() : reply;
      },
    },
  );
  const monitoring = load(
    '../src/lib/api/monitoring.ts',
    { './client': client },
    {
      Date: class extends Date {
        static now() {
          return now;
        }
      },
    },
  );
  const helpers = load('../src/lib/monitoring.ts', { './api/client': client });
  return {
    calls,
    client,
    monitoring,
    helpers,
    service: new monitoring.MonitoringClient(),
    advance: (ms) => {
      now += ms;
    },
    json: (value, status = 200) =>
      replies.push(
        new Response(JSON.stringify(status < 400 ? { data: value } : value), {
          status,
          headers: { 'content-type': 'application/json' },
        }),
      ),
    blob: (type = 'image/png') =>
      replies.push(
        new Response(new Blob(['isolated geometric fixture'], { type })),
      ),
    defer: () => {
      let resolve;
      const promise = new Promise((r) => {
        resolve = r;
      });
      replies.push(() => promise);
      return resolve;
    },
    grant: (
      module = 'activity',
      action = 'read',
      object_id = null,
      ttl = 300000,
    ) =>
      replies.push(
        new Response(
          JSON.stringify({
            data: {
              id: 'isolated-read-grant',
              module,
              action,
              object_id,
              expires_at: new Date(now + ttl).toISOString(),
            },
          }),
          { headers: { 'content-type': 'application/json' } },
        ),
      ),
  };
}
const id = '11111111-1111-4111-8111-111111111111';
test('filter allowlists match published OpenAPI and omit unsupported aggregate/device filters', () => {
  const {
    monitoring: { monitoringQuery },
  } = fixture();
  const query = {
    date_from: '2026-10-01',
    date_to: '2026-10-02',
    q: 'a&b',
    page: '2',
    page_size: '20',
    employee_id: id,
    department_id: id,
    device_id: id,
    status: 'present',
    kind: 'domain',
    state: 'ACTIVE',
    classification: 'neutral',
    tenant_id: id,
    sort: 'duration',
  };
  const schema = JSON.parse(
    readFileSync(
      new URL('../../../docs/contracts/phase4/openapi.json', import.meta.url),
      'utf8',
    ),
  );
  for (const [module, path, aggregate] of [
    ['attendance', '/attendance/records', false],
    ['activity', '/monitoring/activity', false],
    ['usage', '/monitoring/usage/directory', false],
    ['usage', '/monitoring/usage/summary', true],
    ['productivity', '/productivity/analytics', true],
    ['usb', '/monitoring/usb-events', false],
    ['screenshots', '/monitoring/screenshots', false],
  ]) {
    const allowed = schema.paths[`/api/v1${path}`].get.parameters
      .filter((p) => p.in === 'query')
      .map((p) => p.name);
    const actual = new URLSearchParams(
      monitoringQuery(module, query, aggregate),
    );
    for (const key of actual.keys())
      assert.ok(allowed.includes(key), `${path}: ${key}`);
    assert.equal(actual.has('tenant_id'), false);
    assert.equal(actual.has('sort'), false);
    if (aggregate) assert.equal(actual.has('device_id'), false);
  }
});
test('audited read grants are reused in memory and only sent in authenticated headers', async () => {
  const f = fixture();
  f.grant();
  f.json({ items: [], total: 0 });
  f.json({ items: [], total: 0 });
  await f.service.directory('activity', { q: 'a&b' });
  await f.service.directory('activity', { page: '2' });
  assert.equal(f.calls.length, 3);
  const [grant, read] = f.calls;
  assert.deepEqual(JSON.parse(grant.init.body), {
    module: 'activity',
    action: 'read',
    object_id: null,
    reason: 'Authorized activity read in monitoring workspace',
  });
  assert.equal(grant.init.method, 'POST');
  assert.equal(
    read.init.headers.get('X-Monitoring-Access'),
    'isolated-read-grant',
  );
  assert.equal(read.init.headers.get('X-LingaaSys-Request'), 'browser');
  assert.equal(read.init.credentials, 'include');
  assert.equal(read.init.cache, 'no-store');
  assert.equal(
    new URL(read.path, 'http://fixture.invalid').searchParams.get('q'),
    'a&b',
  );
  assert.ok(f.calls.every((c) => !c.path.includes('isolated-read-grant')));
});
test('concurrent reads deduplicate authorization creation and honor grant expiry', async () => {
  const f = fixture();
  f.grant();
  f.json({ items: [] });
  f.json({ items: [] });
  await Promise.all([
    f.service.directory('activity', {}),
    f.service.directory('activity', {}),
  ]);
  assert.equal(f.calls.filter((c) => c.init.method === 'POST').length, 1);
  f.advance(301000);
  f.grant();
  f.json({ items: [] });
  await f.service.directory('activity', {});
  assert.equal(f.calls.filter((c) => c.init.method === 'POST').length, 2);
});
test('grants and pending data cannot cross logout or a new authenticated generation', async () => {
  const f = fixture();
  f.grant();
  const resolve = f.defer();
  const result = f.service.directory('activity', {});
  await new Promise((r) => setTimeout(r, 0));
  f.client.clearAccessToken();
  resolve(new Response(JSON.stringify({ data: { items: [] } })));
  await assert.rejects(result, (e) => e.code === 'session_changed');
  await assert.rejects(
    f.service.directory('activity', {}),
    (e) => e.code === 'session_changed',
  );
  assert.equal(f.calls.length, 2);
});
test('authorization denial prevents a data GET and exposes fresh-MFA guidance', async () => {
  const f = fixture();
  f.json(
    { error: { code: 'fresh_mfa_required', message: 'Authenticate again' } },
    403,
  );
  await assert.rejects(f.service.directory('usb', {}), (e) =>
    f.helpers.monitoringError(e).includes('sign in with MFA'),
  );
  assert.equal(f.calls.length, 1);
});
test('a rejected read grant is discarded so explicit refresh can acquire a new authorization', async () => {
  const f = fixture();
  f.grant();
  f.json(
    { error: { code: 'read_authorization_required', message: 'Expired' } },
    403,
  );
  await assert.rejects(
    f.service.directory('activity', {}),
    (e) => e.code === 'read_authorization_required',
  );
  f.grant();
  f.json({ items: [] });
  await f.service.directory('activity', {});
  assert.equal(f.calls.filter((c) => c.init.method === 'POST').length, 2);
});
test('binary responses arriving after logout are rejected before a Blob URL can be created', async () => {
  const f = fixture();
  f.grant('screenshots', 'content', id);
  const resolve = f.defer();
  const pending = f.service.image({
    id,
    expires_at: new Date(Date.now() + 60000).toISOString(),
  });
  await new Promise((r) => setTimeout(r, 0));
  f.client.clearAccessToken();
  resolve(new Response(new Blob(['geometric fixture'], { type: 'image/png' })));
  await assert.rejects(pending, (e) => e.code === 'session_changed');
});
test('screenshots require object-bound authorization, binary cookie download and earliest expiry', async () => {
  const f = fixture();
  const expires = Date.now() + 60000;
  f.grant('screenshots', 'content', id);
  f.blob();
  const image = await f.service.image({
    id,
    expires_at: new Date(expires).toISOString(),
  });
  assert.equal(image.blob.type, 'image/png');
  assert.equal(image.expires, expires);
  assert.equal(JSON.parse(f.calls[0].init.body).object_id, id);
  assert.equal(
    f.calls[1].path,
    `/monitoring/screenshots/${id}/content?variant=original`,
  );
  assert.equal(
    f.calls[1].init.headers.get('X-Monitoring-Access'),
    'isolated-read-grant',
  );
});
test('non-image media responses and expired authorizations fail closed', async () => {
  const f = fixture();
  f.grant('screenshots', 'content', id);
  f.blob('text/html');
  await assert.rejects(
    f.service.image({
      id,
      expires_at: new Date(Date.now() + 60000).toISOString(),
    }),
    (e) => e.status === 503,
  );
  const expired = fixture();
  expired.grant('activity', 'read', null, -1);
  await assert.rejects(
    expired.service.directory('activity', {}),
    (e) => e.code === 'fresh_mfa_required',
  );
  assert.equal(expired.calls.length, 1);
});
test('export uses a distinct audited grant and sends filters without pagination', async () => {
  const f = fixture();
  f.grant('usage', 'export');
  f.blob('text/csv');
  await f.service.export('usage', {
    page: '4',
    page_size: '20',
    kind: 'domain',
    q: 'training',
  });
  assert.equal(JSON.parse(f.calls[0].init.body).action, 'export');
  const query = new URL(f.calls[1].path, 'http://fixture.invalid').searchParams;
  assert.equal(query.has('page'), false);
  assert.equal(query.get('kind'), 'domain');
});
test('attendance create/correction echo immutable identity and exact revision without duplicate requests', async () => {
  const f = fixture();
  f.json({ id });
  f.json({ id });
  const record = {
    employee_id: id,
    work_date: '2026-10-16',
    time_zone: 'UTC',
    status: 'absent',
    clock_in_at: null,
    clock_out_at: null,
    correction_reason: 'Approved manual record',
  };
  await f.service.saveAttendance(record);
  await f.service.saveAttendance({ ...record, expected_revision: 3 }, id);
  assert.equal(f.calls.length, 2);
  assert.equal(f.calls[0].init.method, 'POST');
  assert.equal(f.calls[1].init.method, 'PATCH');
  assert.equal(JSON.parse(f.calls[1].init.body).expected_revision, 3);
  assert.equal(JSON.parse(f.calls[1].init.body).employee_id, id);
});
test('Employee 360 activity uses its compatible DTO endpoint with an activity read grant', async () => {
  const f = fixture();
  f.grant('activity');
  f.json({
    employee_id: id,
    date: '2026-10-16',
    time_zone: 'UTC',
    intervals: [],
  });
  const result = await f.service.employeeActivity(id, '2026-10-16');
  assert.equal(result.employee_id, id);
  assert.equal(
    f.calls[1].path,
    `/monitoring/employees/${id}/activity?date=2026-10-16`,
  );
  assert.equal(
    f.calls[1].init.headers.get('X-Monitoring-Access'),
    'isolated-read-grant',
  );
});
test('attendance validation rejects ambiguous clocks, mismatched zones, invalid shifts and missing reasons', () => {
  const {
    helpers: { attendanceValidation },
  } = fixture();
  const record = {
    employee_id: id,
    work_date: '2026-10-16',
    time_zone: 'America/Los_Angeles',
    status: 'present',
    clock_in_at: '2026-10-16T09:00:00-07:00',
    clock_out_at: '2026-10-16T17:00:00-07:00',
    correction_reason: 'Authorized correction',
  };
  assert.equal(attendanceValidation(record), '');
  assert.equal(
    attendanceValidation({
      ...record,
      clock_out_at: '2026-10-17T02:00:00-07:00',
    }),
    '',
  );
  for (const patch of [
    { clock_in_at: '2026-10-16T09:00:00' },
    { clock_out_at: '2026-10-15T17:00:00-07:00' },
    { clock_out_at: '2026-10-18T17:00:00-07:00' },
    { work_date: '2026-10-15' },
    { time_zone: 'invalid/zone' },
    { correction_reason: '' },
    { employee_id: 'bad' },
    { status: 'leave' },
    { status: 'incomplete' },
  ])
    assert.notEqual(attendanceValidation({ ...record, ...patch }), '');
});
test('Live View sends only documented session-management operations and never streaming consent approval', async () => {
  const f = fixture();
  for (let n = 0; n < 5; n++) f.json({ id });
  await f.service.requestLive({
    request_id: id,
    device_id: id,
    purpose: 'Authorized assistance',
  });
  await f.service.approveLive(id);
  await f.service.denyLive(id);
  await f.service.endLive(id);
  await f.service.live(id);
  assert.deepEqual(
    f.calls.map((c) => c.init.method ?? 'GET'),
    ['POST', 'POST', 'POST', 'DELETE', 'GET'],
  );
  assert.deepEqual(JSON.parse(f.calls[2].init.body), { consent: 'deny' });
  assert.equal(
    f.calls.some((c) => c.path.includes('/start')),
    false,
  );
});
test('error states distinguish disabled migration, auth, permission, conflict, validation and unavailable service', () => {
  const {
    helpers: { monitoringError, duration, rangeError },
    client: { ApiError },
  } = fixture();
  for (const [status, code, text] of [
    [409, 'migration_required', 'migration'],
    [409, 'capability_unavailable', 'disabled'],
    [401, 'session_changed', 'Sign in'],
    [403, 'forbidden', 'restricted'],
    [404, 'not_found', 'scope'],
    [409, 'revision_conflict', 'Refresh'],
    [422, 'validation_error', 'Invalid'],
    [503, 'service_unavailable', 'temporarily'],
  ])
    assert.ok(
      monitoringError(new ApiError('Invalid', status, code)).includes(text),
    );
  assert.equal(rangeError('2026-10-01', '2026-10-31'), '');
  assert.notEqual(rangeError('2026-10-01', '2026-11-01'), '');
  assert.notEqual(rangeError('2026-02-30', '2026-03-02'), '');
  assert.equal(duration(0), '0h 0m 0s');
  assert.equal(duration(Number.NaN), 'Unavailable');
});
test('fresh MFA guidance is explicit while ordinary fresh-auth uses policy-aware wording', () => {
  const {
    helpers: { monitoringError },
    client: { ApiError },
  } = fixture();
  const mfa = monitoringError(
    new ApiError('Authenticate again', 403, 'fresh_mfa_required'),
  );
  assert.ok(mfa.includes('sign in with MFA'));
  assert.ok(!mfa.includes('required verification'));
  for (const code of [
    'fresh_authentication_required',
    'fresh_auth_required',
    'recent_authentication_required',
  ]) {
    const text = monitoringError(new ApiError('Reauth', 403, code));
    assert.ok(text.includes('sign in and complete the required verification'));
    assert.ok(!text.includes('sign in with MFA'));
  }
});
test('terminal Live View states require a new request UUID while pending retries reuse it', () => {
  const {
    helpers: { shouldRegenerateRequestId },
  } = fixture();
  assert.equal(shouldRegenerateRequestId('', 'a:b', 'ended'), true);
  assert.equal(shouldRegenerateRequestId('', 'a:b', 'denied'), true);
  assert.equal(shouldRegenerateRequestId('', 'a:b', 'expired'), true);
  assert.equal(shouldRegenerateRequestId('', 'a:b', 'failed'), true);
  assert.equal(
    shouldRegenerateRequestId('a:b', 'a:b', 'pending_consent'),
    false,
  );
  assert.equal(shouldRegenerateRequestId('a:b', 'a:c', 'ended'), true);
  assert.equal(shouldRegenerateRequestId('a:b', 'a:b', null), false);
  assert.equal(shouldRegenerateRequestId('a:b', 'a:b', undefined), false);
});
test('Activity and USB scopes hide the unsupported free-text identity search while usage keeps it', () => {
  const source = readFileSync(
    new URL('../src/components/monitoring/shared.tsx', import.meta.url),
    'utf8',
  );
  assert.ok(source.includes("module === 'usage' && ("));
  assert.ok(source.includes('Search identity'));
  assert.ok(source.includes("module === 'attendance' && ("));
  assert.ok(source.includes('Search employee ID'));
  assert.ok(!source.includes("module !== 'screenshots' && ("));
  for (const module of ['activity', 'usb']) {
    assert.ok(
      !source.includes(
        `module === '${module}' && (\n            Search identity`,
      ),
    );
  }
});
test('all monitoring pages initially render loading or permission denial without invented data or actions', () => {
  const component = load('../src/components/MonitoringPage.tsx', {
    './ui': load('../src/components/ui.tsx'),
    '../lib/api/client': {},
    '../lib/api/monitoring': { moduleForPage: (p) => p },
    '../lib/monitoring': { monitoringPermission: (p) => `${p}:view` },
    '../navigation': {
      pages: Object.fromEntries(
        [
          'attendance',
          'activity',
          'apps-urls',
          'productivity',
          'usb-events',
          'screenshots',
          'live-view',
        ].map((p) => [p, { label: p, group: 'Monitoring' }]),
      ),
    },
    './monitoring/MonitoringDirectory': {},
    './monitoring/LiveView': {},
  }).default;
  for (const page of [
    'attendance',
    'activity',
    'apps-urls',
    'productivity',
    'usb-events',
    'screenshots',
    'live-view',
  ]) {
    const html = renderToStaticMarkup(
      createElement(component, {
        page,
        headingRef: null,
        currentUser: { id, is_super_admin: true, permissions: [] },
      }),
    );
    assert.ok(html.includes('Checking monitoring availability'));
    assert.ok(!html.includes('Add manual attendance'));
    assert.ok(!html.includes('<video'));
  }
  const html = renderToStaticMarkup(
    createElement(component, {
      page: 'usb-events',
      headingRef: null,
      currentUser: {
        id,
        is_super_admin: false,
        permissions: ['usb_events:view'],
      },
    }),
  );
  assert.ok(html.includes('Permission denied'));
});
