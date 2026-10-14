import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import test from 'node:test';
import { URL, URLSearchParams } from 'node:url';
import { runInNewContext } from 'node:vm';
import { renderToStaticMarkup } from 'react-dom/server';
import { createElement } from 'react';
import ts from 'typescript';

const source = readFileSync(
  new URL('../src/lib/settings.ts', import.meta.url),
  'utf8',
);
const { outputText } = ts.transpileModule(source, {
  compilerOptions: {
    module: ts.ModuleKind.ES2022,
    target: ts.ScriptTarget.ES2022,
  },
});
const {
  canPerform,
  timeoutSelection,
  validSessionTimeout,
  SESSION_TIMEOUT_MINUTES,
} = await import(`data:text/javascript,${encodeURIComponent(outputText)}`);

// Exercise the real initial render with installed React, without loading the
// live API client or running effects against the development database.
const localRequire = createRequire(import.meta.url);
function component(name, hash) {
  const source = readFileSync(
    new URL(`../src/components/${name}.tsx`, import.meta.url),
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
    URLSearchParams,
    window: { location: { hash } },
    require: (name) => {
      if (name.endsWith('.css')) return {};
      if (name === '../lib/api/client')
        return {
          api: {},
          apiErrorMessage: () => 'Test failure',
          assetUrl: () => null,
        };
      if (name === '../lib/date-time')
        return { formatIstTimestamp: () => '13/10/2026, 03:01 PM IST' };
      if (name === '../lib/settings')
        return {
          canPerform,
          timeoutSelection,
          validSessionTimeout,
          SESSION_TIMEOUT_MINUTES,
        };
      if (name === '../data/operational')
        return {
          getManagedDevices: () => [],
          getOperationalDepartments: () => [],
        };
      if (name === './Toast') return { useToast: () => () => {} };
      if (name === './Skeleton')
        return {
          default: () => createElement('span', null, 'Loading placeholders'),
        };
      if (name === './GlobalSearch') return { default: () => null };
      if (['react', 'react/jsx-runtime', 'qrcode'].includes(name))
        return localRequire(name);
      throw new Error(`Unexpected test import: ${name}`);
    },
  });
  return exports.default;
}

test('session timeout accepts API boundaries and rejects invalid values', () => {
  for (const value of ['5', '15', '45', '240', '1440']) {
    assert.equal(validSessionTimeout(value), true, value);
  }
  for (const value of [
    '',
    '0',
    '1',
    '4',
    '1441',
    '-5',
    '5.5',
    'NaN',
    'Infinity',
    '1e2',
    ' 5 ',
  ]) {
    assert.equal(validSessionTimeout(value), false, value);
  }
});

test('saved preset and custom timeout values remain editable without losing their value', () => {
  for (const minutes of [15, 30, 60]) {
    assert.deepEqual(timeoutSelection(minutes), {
      timeout: String(minutes),
      customTimeout: String(minutes),
    });
  }
  for (const minutes of [5, 45, 240, 1440]) {
    assert.deepEqual(timeoutSelection(minutes), {
      timeout: 'custom',
      customTimeout: String(minutes),
    });
  }
});

test('view-only permissions do not grant configuration or assignment actions', () => {
  const user = {
    is_super_admin: false,
    permissions: [
      'organization_settings:view',
      'security_settings:view',
      'devices:view',
      'agents:view',
    ],
  };
  assert.equal(canPerform(null, 'devices:edit'), false);
  assert.equal(canPerform(user, 'devices:view'), true);
  for (const permission of [
    'organization_settings:configure',
    'security_settings:configure',
    'devices:edit',
    'agents:configure',
  ]) {
    assert.equal(canPerform(user, permission), false, permission);
  }
  assert.equal(
    canPerform({ ...user, permissions: ['devices:edit'] }, 'devices:edit'),
    true,
  );
  assert.equal(
    canPerform({ ...user, is_super_admin: true }, 'devices:edit'),
    true,
  );
});

test('Dashboard initial render shows loading instead of invented zero-count success', () => {
  const html = renderToStaticMarkup(
    createElement(component('Dashboard', '#/dashboard'), {
      headingRef: null,
      canSearch: false,
      canNavigate: () => true,
    }),
  );
  assert.match(html, /Loading dashboard summary/);
  assert.doesNotMatch(
    html,
    /No enrolled devices|No agents connected|No alerts|View online devices/,
  );
  assert.match(html, /Detailed agent health is not yet available/);
  assert.match(html, /Active and idle activity is not yet collected/);
});

test('every data-backed Settings section initially hides default editable values', () => {
  for (const section of [
    'organization',
    'branding',
    'security',
    'privacy',
    'notifications',
    'retention',
  ]) {
    const html = renderToStaticMarkup(
      createElement(component('Settings', `#/settings?section=${section}`), {
        headingRef: null,
        currentUser: { is_super_admin: true, permissions: [] },
        logo: null,
        onLogoChange: () => {},
        onOrganizationNameChange: () => {},
        theme: 'light',
        onThemeChange: () => {},
      }),
    );
    assert.match(html, /Loading saved settings/, section);
    assert.doesNotMatch(
      html,
      /<input|<select|Save Settings|Save Security Settings|Save Privacy Settings/,
      section,
    );
  }
});

test('Settings direct links to restricted sections do not render configuration controls', () => {
  const html = renderToStaticMarkup(
    createElement(component('Settings', '#/settings?section=privacy'), {
      headingRef: null,
      currentUser: {
        is_super_admin: false,
        permissions: ['security_settings:view'],
      },
      logo: null,
      onLogoChange: () => {},
      onOrganizationNameChange: () => {},
      theme: 'light',
      onThemeChange: () => {},
    }),
  );
  assert.match(html, /This settings section is unavailable to your role/);
  assert.doesNotMatch(
    html,
    /<input|Save Privacy Settings|Loading saved settings/,
  );
});
