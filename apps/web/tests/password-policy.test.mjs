import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { URL } from 'node:url';
import { runInNewContext } from 'node:vm';
import ts from 'typescript';

const source = readFileSync(
  new URL('../src/lib/password-policy.ts', import.meta.url),
  'utf8',
);
const { outputText } = ts.transpileModule(source, {
  compilerOptions: {
    module: ts.ModuleKind.CommonJS,
    target: ts.ScriptTarget.ES2022,
  },
});
const exports = {};
runInNewContext(outputText, { exports });
const {
  passwordPolicyErrors,
  passwordConfirmationError,
  PASSWORD_REQUIREMENTS,
} = exports;

test('all required lengths above the minimum are accepted without a fixed maximum', () => {
  for (const length of [14, 16, 32, 64, 256, 4096]) {
    const password = 'Aa1!' + 'x'.repeat(length - 4);
    assert.equal(passwordPolicyErrors(password).length, 0);
  }
  assert.match(
    passwordPolicyErrors('Aa1!' + 'x'.repeat(9)).join(' '),
    /14 characters/,
  );
});

test('each ASCII character group is independently required', () => {
  for (const [password, expected] of [
    ['a1!' + 'x'.repeat(13), 'uppercase ASCII'],
    ['A1!' + 'X'.repeat(13), 'lowercase ASCII'],
    ['Aa!' + 'x'.repeat(13), 'ASCII digit'],
    ['Aa1' + 'x'.repeat(13), 'ASCII punctuation'],
    ['x'.repeat(16), 'uppercase ASCII'],
  ]) {
    assert.match(
      passwordPolicyErrors(password).join(' '),
      new RegExp(expected),
    );
  }
});

test('Unicode code points count toward length but not ASCII groups or punctuation', () => {
  assert.match(passwordPolicyErrors('Aa1!😀é').join(' '), /14 characters/);
  assert.equal(passwordPolicyErrors('Aa1!' + '😀'.repeat(12)).length, 0);
  assert.equal(passwordPolicyErrors('Aa1!' + 'é'.repeat(12)).length, 0);
  assert.match(
    passwordPolicyErrors('Aa1' + '😀'.repeat(13)).join(' '),
    /ASCII punctuation/,
  );
  assert.match(
    passwordPolicyErrors('Aa١!' + 'x'.repeat(12)).join(' '),
    /ASCII digit/,
  );
  assert.match(
    passwordPolicyErrors('Ａa1!' + 'x'.repeat(12)).join(' '),
    /uppercase ASCII/,
  );
  assert.match(
    passwordPolicyErrors('Aa1!' + 'x'.repeat(11) + '\ud800').join(' '),
    /invalid Unicode/,
  );
  assert.match(PASSWORD_REQUIREMENTS, /14 or more/);
});

test('common and account-specific passwords are rejected', () => {
  assert.match(
    passwordPolicyErrors('Password123456!').join(' '),
    /commonly used/,
  );
  assert.match(
    passwordPolicyErrors('PolicyOwner2026!', { username: 'policyowner' }).join(
      ' ',
    ),
    /username, email name, or display name/,
  );
  assert.match(
    passwordPolicyErrors('JaneSmith2026!Aa', {
      displayName: 'Jane Smith',
    }).join(' '),
    /username, email name, or display name/,
  );
  assert.match(
    passwordPolicyErrors('contact2026!AaBb', {
      email: 'contact@example.com',
    }).join(' '),
    /username, email name, or display name/,
  );
  assert.match(
    passwordPolicyErrors('LingaaSys360!Aa1').join(' '),
    /organization name/,
  );
});

test('confirmation compares unchanged password text', () => {
  const password = 'Aa1!' + 'x'.repeat(12);
  assert.equal(passwordConfirmationError(password, password), null);
  assert.equal(
    passwordConfirmationError(password, password + ' '),
    'Passwords do not match.',
  );
});
