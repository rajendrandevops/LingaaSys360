import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import test from 'node:test';
import { URL } from 'node:url';
import { runInNewContext } from 'node:vm';
import ts from 'typescript';

const localRequire = createRequire(import.meta.url);
const source = readFileSync(
  new URL('../src/components/EmployeeEndpointSecurity.tsx', import.meta.url),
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
  require(name) {
    if (name === '../lib/api/client')
      return {
        api: {
          deviceById() {
            throw new Error('No request allowed in initial render');
          },
        },
        apiErrorMessage: () => 'Unavailable',
      };
    if (name === '../lib/date-time')
      return { formatIstTimestamp: () => 'Fixture time' };
    if (name === 'react' || name === 'react/jsx-runtime')
      return localRequire(name);
    throw new Error(`Unexpected dependency: ${name}`);
  },
});
function render(props = {}) {
  return renderToStaticMarkup(
    createElement(exports.default, {
      employee: {
        id: 'employee-one',
        employee_code: 'QA-ONE',
        display_name: 'Fixture Employee',
        department_name: 'Fixture Department',
      },
      deviceId: 'endpoint-one',
      canRead: true,
      canConfigure: true,
      isRoot: true,
      onInspect() {},
      ...props,
    }),
  );
}
test('security waits for verified endpoint ownership before offering credential actions', () => {
  const html = render();
  assert.match(html, /Loading selected endpoint/);
  assert.doesNotMatch(
    html,
    /Manage Agent Credential|Authorize Replacement|Revoke Token/,
  );
});
test('missing device read permission exposes no endpoint facts or actions', () => {
  const html = render({ canRead: false, isRoot: false, canConfigure: false });
  assert.match(html, /Device-view permission is required/);
  assert.doesNotMatch(
    html,
    /Loading selected endpoint|Stable device ID|Generate Employee Enrollment Credential|Issue Endpoint Removal Authorization|Manage Agent Credential/,
  );
});
test('zero-endpoint employee workspace offers employee-bound enrollment without fake credentials', () => {
  const html = render({ deviceId: null });
  assert.match(html, /No endpoint is assigned/);
  assert.match(html, /Employee Enrollment Credential/);
  assert.match(html, /Generate Employee Enrollment Credential/);
  assert.match(
    html,
    /Issuing a new credential revokes the previous active credential/,
  );
  assert.doesNotMatch(html, /textarea|one-time.*value/i);
});

test('agent viewers cannot issue enrollment authorizations for a zero-endpoint employee', () => {
  const html = render({ deviceId: null, canConfigure: false, isRoot: false });
  assert.match(html, /Agent configuration permission is required/);
  assert.doesNotMatch(
    html,
    /<button[^>]*>Generate Employee Enrollment Credential/,
  );
  assert.doesNotMatch(
    html,
    /Issue Endpoint Removal Authorization|Authorize replacement/,
  );
});
test('endpoint removal explains its authorization flow and MSI enforcement limitation', () => {
  const html = render();
  assert.match(html, /Loading selected endpoint/);
  assert.doesNotMatch(html, /Issue Endpoint Removal Authorization/);
  assert.match(source, /Authorized Endpoint Removal/);
  assert.match(source, /five-minute, single-use\s+code bound to this endpoint/);
  assert.match(
    source,
    /current MSI\/Apps &amp;\s+Features\s+uninstall path does not redeem this authorization/,
  );
  assert.doesNotMatch(
    html,
    /textarea|localStorage|sessionStorage|Authorize Replacement/,
  );
});

test('security metadata failures identify the affected request and can be retried', () => {
  assert.match(source, /Endpoint removal authorization status/);
  assert.match(source, /Promise\.allSettled/);
  assert.match(source, /Retry endpoint security status/);
  assert.match(source, /Recent MFA/);
});
