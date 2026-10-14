import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import test from 'node:test';
import { URL } from 'node:url';
import { runInNewContext } from 'node:vm';
import ts from 'typescript';

function load(source, globals = {}) {
  const { outputText } = ts.transpileModule(source, {
    compilerOptions: {
      module: ts.ModuleKind.CommonJS,
      target: ts.ScriptTarget.ES2022,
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
      assert.equal(name, '../authentication');
      return {
        challengeExpired: (deadline) => challengeExpired(deadline, now),
      };
    },
    Date: class extends Date {
      static now() {
        return now;
      }
    },
    Headers: globalThis.Headers,
    FormData: globalThis.FormData,
    URL,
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
      if (name.endsWith('.css')) return {};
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
        return { BrandMark: () => createElement('span', null, 'Brand') };
      if (['react', 'react/jsx-runtime', 'qrcode'].includes(name))
        return require(name);
      throw new Error(`Unexpected test import: ${name}`);
    },
  });
  return renderToStaticMarkup(
    createElement(exports.default, { screen: 'verify', logo: null }),
  );
}

test('required enrollment renders setup controls and recovery guidance without secrets', () => {
  const html = renderAuth('two_factor_enrollment_required');
  assert.match(html, /Secure your account/);
  assert.match(html, /Restart setup/);
  assert.match(html, /Cancel and sign out/);
  assert.match(html, /Required MFA cannot be skipped/);
  assert.doesNotMatch(html, /synthetic-pending-token|otpauth:\/\//);
});

test('required password change presents the shared policy without a fixed maximum', () => {
  const html = renderAuth('password_change_required');
  assert.ok(html.includes(passwordPolicy.PASSWORD_REQUIREMENTS));
  assert.equal(html.includes('maxLength='), false);
  assert.equal(html.includes('minLength='), false);
});

test('second factor screen offers recovery-code login', () => {
  const html = renderAuth('second_factor_required');
  assert.match(html, /Use a recovery code/);
  assert.match(html, /Verify and continue/);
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
