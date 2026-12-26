import { brandingModule } from './branding-fixture.mjs';
import assert from 'node:assert/strict';
import { Blob } from 'node:buffer';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import test from 'node:test';
import { URL, URLSearchParams } from 'node:url';
import { runInNewContext } from 'node:vm';
import ts from 'typescript';

function load(source, globals = {}) {
  const { outputText } = ts.transpileModule(source, {
    compilerOptions: {
      module: ts.ModuleKind.CommonJS,
      target: ts.ScriptTarget.ES2022,
      jsx: ts.JsxEmit.ReactJSX,
    },
  });
  const exports = {};
  runInNewContext(outputText, { exports, ...globals });
  return exports;
}
const helper = readFileSync(
  new URL('../src/lib/authentication.ts', import.meta.url),
  'utf8',
);
const { validVerificationCode, challengeExpired } = load(helper);
const passwordPolicy = load(
  readFileSync(
    new URL('../src/lib/password-policy.ts', import.meta.url),
    'utf8',
  ),
);
const apiErrorHelpers = load(
  readFileSync(new URL('../src/lib/api/errors.ts', import.meta.url), 'utf8'),
);

test('verification accepts TOTP or correctly shaped recovery codes only', () => {
  assert.equal(validVerificationCode('123456'), true);
  assert.equal(validVerificationCode('abcd1234-1234abcd', true), true);
  for (const value of ['12345', '12a456', '1234567', 'ABCD1234-1234ABCD'])
    assert.equal(validVerificationCode(value), false);
  for (const value of ['123456', 'ABCDEFGH-12345678', '1234567812345678'])
    assert.equal(validVerificationCode(value, true), false);
});

test('challenge expiry uses the deadline rather than inactivity extensions', () => {
  assert.equal(challengeExpired(1000, 999), false);
  assert.equal(challengeExpired(1000, 1000), true);
  assert.equal(challengeExpired(0, 1000), false);
});

function client(globals = {}) {
  let now = 1000;
  const requests = [];
  const replies = [];
  const source = readFileSync(
    new URL('../src/lib/api/client.ts', import.meta.url),
    'utf8',
  ).replaceAll('import.meta.env', '({ DEV: false })');
  const client = load(source, {
    require: (name) => {
      if (name === '../lib/branding' || name === './lib/branding')
        return brandingModule;
      if (name === '../authentication')
        return {
          challengeExpired: (deadline) => challengeExpired(deadline, now),
        };
      if (name === './errors') return apiErrorHelpers;
      assert.fail(`Unexpected API client dependency: ${name}`);
    },
    Date: class extends Date {
      static now() {
        return now;
      }
    },
    AbortController: globalThis.AbortController,
    DOMException: globalThis.DOMException,
    setTimeout: globalThis.setTimeout,
    clearTimeout: globalThis.clearTimeout,
    Headers: globalThis.Headers,
    FormData: globalThis.FormData,
    URL,
    URLSearchParams,
    fetch: async (url, init) => {
      requests.push({ url, init });
      const reply = replies.shift();
      assert.ok(
        reply,
        'every network request must have an isolated fake response',
      );
      if (reply.networkFailure)
        throw new Error('Synthetic unavailable service');
      return {
        status: reply.status ?? 200,
        ok: (reply.status ?? 200) < 400,
        json: async () => reply.body,
        blob: async () => reply.blob,
      };
    },
    ...globals,
  });
  return {
    ...client,
    requests,
    replies,
    advance: (ms) => {
      now += ms;
    },
  };
}
const pending = {
  authentication_state: 'two_factor_enrollment_required',
  pending_token: 'isolated-pending-token',
  access_token: null,
  method: 'totp',
  expires_in_seconds: 60,
};

test('PDF export posts only report filters and preserves protected blob transport', async () => {
  const c = client();
  const blob = new Blob(['isolated transport fixture'], {
    type: 'application/pdf',
  });
  c.replies.push({ blob });
  const result = await c.api.exportPdfReport({
    kind: 'assignments',
    q: 'North & West',
    date_from: '2026-01-01',
    date_to: '2026-01-31',
    page: '4',
    page_size: '20',
    department_id: 'ignored',
  });
  assert.equal(result.blob, blob);
  assert.equal(result.filename, 'lingaasys360-assignments.pdf');
  const { url, init } = c.requests[0];
  assert.equal(url, '/api/v1/governance/reports/pdf');
  assert.equal(init.method, 'POST');
  assert.equal(init.credentials, 'include');
  assert.equal(init.cache, 'no-store');
  assert.equal(init.headers.get('X-LingaaSys-Request'), 'browser');
  assert.deepEqual(JSON.parse(init.body), {
    kind: 'assignments',
    q: 'North & West',
    date_from: '2026-01-01',
    date_to: '2026-01-31',
  });
});

test('PDF export rejects unsupported types and unexpected response content', async () => {
  const c = client();
  await assert.rejects(
    c.api.exportPdfReport({ kind: '../../secret' }),
    /does not support/,
  );
  assert.equal(c.requests.length, 0);
  c.replies.push({ blob: new Blob(['<html>'], { type: 'text/html' }) });
  await assert.rejects(c.api.exportPdfReport({}), /did not return a PDF/);
});

test('PDF errors preserve authentication and validation error messages', async () => {
  for (const status of [401, 403, 404, 409, 422, 503]) {
    const c = client();
    c.replies.push({
      status,
      body: {
        error: { code: 'fixture_error', message: 'Fixture export refused' },
      },
    });
    await assert.rejects(c.api.exportPdfReport({ kind: 'alerts' }), (error) => {
      assert.equal(error.status, status);
      assert.equal(error.message, 'Fixture export refused');
      return true;
    });
  }
});

test('pending tokens remain in memory and never become bearer authorization', async () => {
  const c = client();
  c.replies.push({ body: { data: pending } }, { body: { data: {} } });
  await c.api.login({ username: 'isolated', password: 'synthetic' });
  assert.equal(c.hasAccessToken(), false);
  await c.api.startChallengeTotp();
  const request = c.requests[1];
  assert.equal(request.init.headers.has('Authorization'), false);
  assert.equal(
    JSON.parse(request.init.body).pending_token,
    pending.pending_token,
  );
  c.advance(60_000);
  assert.equal(c.pendingAuthentication().token, null);
  assert.throws(() => c.api.startChallengeTotp(), /Sign in again/);
  assert.equal(c.requests.length, 2);
});

test('successful MFA clears the pending token and permits authenticated APIs', async () => {
  const c = client();
  c.replies.push(
    { body: { data: pending } },
    {
      body: {
        data: {
          ...pending,
          authentication_state: 'authenticated',
          access_token: 'isolated-session-token',
          pending_token: null,
        },
      },
    },
    { body: { data: {} } },
  );
  await c.api.login({ username: 'isolated', password: 'synthetic' });
  await c.api.verifyChallengeTotp('123456');
  assert.equal(c.pendingAuthentication().token, null);
  assert.equal(c.hasAccessToken(), true);
  await c.api.me();
  assert.equal(c.requests[2].init.headers.has('Authorization'), false);
});

test('MFA password continuation remains pending until the required password changes', async () => {
  const c = client();
  c.replies.push(
    { body: { data: pending } },
    {
      body: {
        data: {
          ...pending,
          authentication_state: 'password_change_required',
          pending_token: 'isolated-verified-password-continuation',
          recovery_codes: ['ISOLATED-TEST-CODE'],
        },
      },
    },
    {
      body: {
        data: {
          ...pending,
          authentication_state: 'authenticated',
          pending_token: null,
          access_token: 'isolated-post-change-session',
        },
      },
    },
  );
  await c.api.login({ username: 'isolated', password: 'synthetic' });
  const verified = await c.api.verifyChallengeTotp('123456');
  assert.equal(verified.recovery_codes.length, 1);
  assert.equal(c.pendingAuthentication().state, 'password_change_required');
  assert.equal(c.hasAccessToken(), false);
  await c.api.pendingPasswordChange(
    'synthetic-new-password',
    'synthetic-new-password',
  );
  assert.equal(
    JSON.parse(c.requests[2].init.body).pending_token,
    'isolated-verified-password-continuation',
  );
  assert.equal(c.requests[2].init.headers.has('Authorization'), false);
  assert.equal(c.pendingAuthentication().token, null);
  assert.equal(c.hasAccessToken(), true);
});

test('profile username change uses the cookie API and clears authentication after revocation', async () => {
  const c = client();
  c.replies.push({ body: { data: { username: 'isolated' } } });
  await c.api.me();
  c.replies.push({
    body: {
      data: { user: { username: 'new-isolated' }, sessions_revoked: true },
    },
  });
  await c.api.updateProfile({
    username: 'new-isolated',
    display_name: 'Fixture Name',
    current_password: 'fixture-only-password',
  });
  assert.equal(c.requests[1].url, '/api/v1/auth/profile');
  assert.equal(c.requests[1].init.method, 'PATCH');
  assert.equal(c.requests[1].init.credentials, 'include');
  assert.equal(c.requests[1].init.headers.has('Authorization'), false);
  assert.equal(c.hasAccessToken(), false);
});

test('locked challenges clear pending authentication without sending more setup requests', async () => {
  const c = client();
  c.replies.push(
    { body: { data: pending } },
    {
      status: 429,
      body: { error: { code: 'challenge_locked', message: 'Sign in again' } },
    },
  );
  await c.api.login({ username: 'isolated', password: 'synthetic' });
  await assert.rejects(c.api.verifyChallengeTotp('123456'), /Sign in again/);
  assert.equal(c.pendingAuthentication().token, null);
});

test('explicit restart is sent and cancellation clears pending authentication', async () => {
  const c = client();
  c.replies.push(
    { body: { data: pending } },
    { body: { data: {} } },
    { status: 204 },
  );
  await c.api.login({ username: 'isolated', password: 'synthetic' });
  await c.api.startChallengeTotp(true);
  assert.equal(JSON.parse(c.requests[1].init.body).restart, true);
  await c.api.cancelChallengeTotp();
  assert.equal(c.pendingAuthentication().token, null);
  assert.equal(c.hasAccessToken(), false);
});

function renderAuth(state, token = 'synthetic-pending-token') {
  const require = createRequire(import.meta.url);
  const source = readFileSync(
    new URL('../src/components/AuthPreview.tsx', import.meta.url),
    'utf8',
  );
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
    window: { location: { hash: '#/verify' } },
    require: (name) => {
      if (name === '../lib/branding' || name === './lib/branding')
        return brandingModule;
      if (name.endsWith('.css')) return {};
      if (name === '../lib/webauthn')
        return {
          browserCeremony: () => {
            throw new Error('Unexpected ceremony in TOTP-only fixture');
          },
        };
      if (name === './PasskeySecurity') return { default: () => null };
      if (name === '../lib/routes')
        return { restoredRoute: () => '#/dashboard' };
      if (name === '../lib/authentication') return { validVerificationCode };
      if (name === '../lib/password-policy') return passwordPolicy;
      if (name === '../lib/api/client')
        return {
          api: {},
          pendingAuthentication: () => ({ state, token, expiresAt: 0 }),
          clearAccessToken: () => {},
        };
      if (name === './ui')
        return {
          BrandLogo: () => createElement('span', null, 'LingaaSys360'),
        };
      if (['react', 'react/jsx-runtime', 'qrcode'].includes(name))
        return require(name);
      throw new Error(`Unexpected test import: ${name}`);
    },
  });
  return renderToStaticMarkup(
    createElement(exports.default, { screen: 'verify', logo: null }),
  );
}

test('recovery failures use concise assistance instead of exposing internal details', () => {
  const source = readFileSync(
    new URL('../src/components/AuthPreview.tsx', import.meta.url),
    'utf8',
  );
  const presentation = load(source, {
    require: (name) => {
      if (name === '../lib/branding' || name === './lib/branding')
        return brandingModule;
      if (name.endsWith('.css')) return {};
      if (name === '../lib/webauthn')
        return {
          browserCeremony: () => {
            throw new Error('Unexpected ceremony in TOTP-only fixture');
          },
        };
      if (name === './PasskeySecurity') return { default: () => null };
      if (name === '../lib/api/client')
        return { apiErrorMessage: (error) => error.message };
      return {};
    },
  });
  assert.equal(
    presentation.authErrorMessage({
      code: 'mfa_recovery_required',
      message: 'Root administrators must use internal recovery procedures.',
    }),
    'Unable to verify your account. Contact your IT administrator.',
  );
  assert.equal(
    presentation.authErrorMessage({
      code: 'verification_invalid',
      message: 'The verification code is incorrect.',
    }),
    'The verification code is incorrect.',
  );
});

test('required enrollment renders setup controls and recovery guidance without secrets', () => {
  const html = renderAuth('two_factor_enrollment_required');
  assert.match(html, /Set up your authenticator/);
  assert.match(html, /Restart setup/);
  assert.match(html, /Cancel and sign out/);
  assert.match(
    html,
    /Having trouble verifying\? Contact your IT administrator\./,
  );
  assert.doesNotMatch(
    html,
    /Root administrators|documented local|Required MFA cannot be skipped/,
  );
  assert.doesNotMatch(html, /synthetic-pending-token|otpauth:\/\//);
});

test('required password change presents the shared policy without native input truncation', () => {
  const html = renderAuth('password_change_required');
  assert.ok(html.includes(passwordPolicy.PASSWORD_REQUIREMENTS));
  assert.equal(html.includes('maxLength='), false);
  assert.equal(html.includes('minLength='), false);
});

test('password policy is fetched again instead of reusing stale role metadata', async () => {
  const c = client();
  c.replies.push({
    body: {
      data: { min_length: 14, max_length: 128, require_categories: true },
    },
  });
  assert.equal((await c.api.passwordPolicy()).min_length, 14);
  c.replies.push({
    body: {
      data: { min_length: 6, max_length: 128, require_categories: false },
    },
  });
  assert.equal((await c.api.passwordPolicy()).min_length, 6);
  assert.equal(c.requests.length, 2);
  assert.ok(
    c.requests.every((item) => item.url.endsWith('/auth/password-policy')),
  );
});

test('second factor screen offers recovery-code login', () => {
  const html = renderAuth('second_factor_required');
  assert.match(html, /Use a recovery code/);
  assert.match(html, /Verify and continue/);
  assert.match(html, /Verify your identity/);
  assert.match(
    html,
    /Enter the six-digit verification code from your authenticator app\./,
  );
  assert.match(html, /Sign in with another account/);
  assert.match(html, /aria-describedby="auth-verification-description"/);
  assert.doesNotMatch(
    html,
    /Root administrators|documented local|Required MFA cannot be skipped/,
  );
  assert.doesNotMatch(html, /Restart setup/);
});

test('missing in-memory challenge renders the expired flow', () => {
  const html = renderAuth(null, null);
  assert.match(html, /Verification expired/);
  assert.match(html, /Return to sign in/);
  assert.doesNotMatch(html, /Verify and continue/);
});

test('a fresh client restores cookie authentication without a persisted token', async () => {
  const c = client();
  c.replies.push({ body: { data: { username: 'isolated' } } });
  assert.equal(c.hasAccessToken(), false);
  await c.api.me();
  assert.equal(c.hasAccessToken(), true);
  assert.equal(c.requests[0].init.credentials, 'include');
  assert.equal(
    c.requests[0].init.headers.get('X-LingaaSys-Request'),
    'browser',
  );
  assert.equal(c.requests[0].init.headers.has('Authorization'), false);
});

test('permission failures keep an authenticated session intact', async () => {
  const c = client();
  c.replies.push(
    { body: { data: { username: 'isolated' } } },
    { status: 403, body: { error: { message: 'Permission denied' } } },
  );
  await c.api.me();
  await assert.rejects(c.api.departments(), /Permission denied/);
  assert.equal(c.hasAccessToken(), true);
});

test('an old request failure cannot clear a newly authenticated session', async () => {
  const c = client();
  c.replies.push({ body: { data: { username: 'isolated' } } });
  await c.api.me();
  let release;
  const body = new Promise((resolve) => {
    release = resolve;
  });
  c.replies.push({ status: 401, body });
  const oldRequest = c.api.departments();
  c.replies.push({
    body: {
      data: {
        ...pending,
        authentication_state: 'authenticated',
        access_token: 'new-isolated-session',
        pending_token: null,
      },
    },
  });
  await c.api.login({ username: 'isolated', password: 'synthetic' });
  release({ error: { message: 'Old session expired' } });
  await assert.rejects(oldRequest, /Old session expired/);
  assert.equal(c.hasAccessToken(), true);
});

test('offline logout cannot silently restore a still-valid server cookie', async () => {
  const storage = new Map();
  const events = [];
  const c = client({
    window: {
      sessionStorage: {
        setItem: (k, v) => storage.set(k, v),
        getItem: (k) => storage.get(k),
        removeItem: (k) => storage.delete(k),
      },
      dispatchEvent: (event) => events.push(event.detail),
    },
    CustomEvent: class {
      constructor(name, options) {
        this.detail = options.detail;
      }
    },
  });
  c.replies.push(
    { body: { data: { username: 'isolated' } } },
    { networkFailure: true },
  );
  await c.api.me();
  await assert.rejects(c.api.logout(), /Service temporarily unavailable/);
  assert.equal(c.hasAccessToken(), false);
  assert.equal(storage.get('lingaasys-signed-out'), 'true');
  assert.equal(events.join(','), 'logout');
  await assert.rejects(c.api.me(), /Signed out/);
  assert.equal(c.requests.length, 2);
  c.replies.push({
    body: {
      data: {
        ...pending,
        authentication_state: 'authenticated',
        access_token: 'isolated-fresh-session',
        pending_token: null,
      },
    },
  });
  await c.api.login({ username: 'isolated', password: 'synthetic' });
  assert.equal(storage.has('lingaasys-signed-out'), false);
});

test('paged directories encode filters and current summary dates without mutation requests', async () => {
  const c = client();
  c.replies.push(
    ...Array.from({ length: 3 }, () => ({
      body: { data: { items: [], total: 0 } },
    })),
  );
  await c.api.deviceDirectory({
    q: 'Name & IP',
    departmentId: 'department',
    employeeId: 'employee',
    view: 'Offline',
    page: 3,
  });
  await c.api.adminUserDirectory({
    q: 'Person & Role',
    roleId: 'role',
    status: 'disabled',
    page: 2,
  });
  await c.api.monitoringSummary('2026-10-01', '2026-10-15');
  const devices = new URL(c.requests[0].url, 'http://fixture');
  assert.equal(devices.pathname, '/api/v1/devices/directory');
  assert.equal(devices.searchParams.get('q'), 'Name & IP');
  assert.equal(devices.searchParams.get('view'), 'Offline');
  assert.equal(devices.searchParams.get('page'), '3');
  assert.equal(devices.searchParams.get('page_size'), '20');
  const users = new URL(c.requests[1].url, 'http://fixture');
  assert.equal(users.searchParams.get('status'), 'disabled');
  assert.equal(users.searchParams.get('role_id'), 'role');
  const summary = new URL(c.requests[2].url, 'http://fixture');
  assert.equal(summary.searchParams.get('date_from'), '2026-10-01');
  assert.equal(summary.searchParams.get('date_to'), '2026-10-15');
  assert.ok(
    c.requests.every(
      ({ init }) => !init.body && (!init.method || init.method === 'GET'),
    ),
  );
});

test('replacement enrollment and revocation use explicit protected mutation contracts', async () => {
  const c = client();
  c.replies.push({ body: { data: {} } }, { status: 204 });
  await c.api.createAgentEnrollment('fixture-device');
  await c.api.revokeAgentCredential('fixture-device');
  assert.equal(c.requests[0].init.method, 'POST');
  assert.equal(
    JSON.parse(c.requests[0].init.body).replacement_device_id,
    'fixture-device',
  );
  assert.match(
    c.requests[1].url,
    /devices\/fixture-device\/agent-credential\/revoke$/,
  );
  assert.equal(c.requests[1].init.method, 'POST');
});

test('governance reads retain encoded filters and exports use authenticated no-store requests', async () => {
  const c = client();
  c.replies.push(
    { body: { data: { items: [], total: 0 } } },
    { body: { data: { csv: 'id\r\n', filename: 'fixture.csv' } } },
    { body: { data: { items: [], total: 0 } } },
  );
  await c.api.governanceDirectory('audit', {
    q: 'role & actor',
    page: '2',
    date_from: '2026-10-01',
    action: 'role.updated',
  });
  const report = await c.api.exportReport({
    kind: 'alerts',
    q: 'name & scope',
    page: '2',
  });
  await c.api.policyDirectory({
    q: 'department & target',
    status: 'disabled',
    scope: 'department',
  });
  const audit = new URL(c.requests[0].url, 'http://fixture');
  assert.equal(audit.pathname, '/api/v1/governance/audit');
  assert.equal(audit.searchParams.get('q'), 'role & actor');
  assert.equal(audit.searchParams.get('page'), '2');
  assert.equal(audit.searchParams.get('action'), 'role.updated');
  assert.equal(
    new URL(c.requests[1].url, 'http://fixture').searchParams.get('format'),
    'csv_data',
  );
  assert.equal(
    new URL(c.requests[2].url, 'http://fixture').searchParams.get('scope'),
    'department',
  );
  assert.equal(report.filename, 'fixture.csv');
  assert.ok(
    c.requests.every(
      ({ init }) => init.credentials === 'include' && init.cache === 'no-store',
    ),
  );
});

test('role and alert changes use explicit mutation methods and payloads', async () => {
  const c = client();
  c.replies.push(...Array.from({ length: 4 }, () => ({ body: { data: {} } })), {
    status: 204,
  });
  const payload = {
    name: 'Fixture Role',
    description: 'Fixture only',
    permission_keys: ['dashboard:view'],
  };
  await c.api.writeRole(undefined, payload);
  await c.api.writeRole('fixture-role', payload);
  await c.api.transitionAlert('fixture-alert', 'acknowledged');
  await c.api.evaluateAlerts();
  await c.api.deleteRole('fixture-role');
  assert.deepEqual(
    c.requests.map(({ init }) => init.method),
    ['POST', 'PUT', 'PATCH', 'POST', 'DELETE'],
  );
  assert.deepEqual(JSON.parse(c.requests[2].init.body), {
    status: 'acknowledged',
  });
  assert.equal(JSON.parse(c.requests[0].init.body).name, 'Fixture Role');
});
