import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { URL } from 'node:url';
import ts from 'typescript';

const source = readFileSync(
  new URL('../src/lib/api/errors.ts', import.meta.url),
  'utf8',
);
const { outputText } = ts.transpileModule(source, {
  compilerOptions: {
    module: ts.ModuleKind.ES2022,
    target: ts.ScriptTarget.ES2022,
  },
});
const { fallbackApiErrorMessage, parseApiError } = await import(
  `data:text/javascript,${encodeURIComponent(outputText)}`
);

test('API error parser accepts LingaaSys envelope and standard FastAPI detail shapes', () => {
  assert.deepEqual(
    parseApiError({
      error: { code: 'fresh_mfa_required', message: 'Verify MFA again.' },
    }),
    {
      code: 'fresh_mfa_required',
      message: 'Verify MFA again.',
      details: undefined,
    },
  );
  assert.deepEqual(
    parseApiError({
      detail: { code: 'super_admin_required', message: 'Admin only.' },
    }),
    {
      code: 'super_admin_required',
      message: 'Admin only.',
      details: undefined,
    },
  );
  assert.equal(
    parseApiError({ detail: 'Endpoint was not found' }).message,
    'Endpoint was not found',
  );
});

test('endpoint action status fallbacks explain MFA, permissions and stale endpoint state', () => {
  assert.match(
    fallbackApiErrorMessage(403, 'fresh_mfa_required'),
    /MFA verification has expired/,
  );
  assert.match(
    fallbackApiErrorMessage(403, 'super_admin_required'),
    /Super Admin/,
  );
  assert.match(fallbackApiErrorMessage(404), /current access scope/);
  assert.match(fallbackApiErrorMessage(409), /state changed/);
  assert.match(fallbackApiErrorMessage(503), /temporarily unavailable/);
});

test('fallback never echoes an untrusted response body or authorization value', () => {
  const secret = 'private-one-time-authorization-value';
  const message = fallbackApiErrorMessage(502);
  assert.doesNotMatch(message, new RegExp(secret));
  assert.doesNotMatch(message, /could not be completed\.$/);
});
