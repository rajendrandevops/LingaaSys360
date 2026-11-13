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
  passwordRequirements,
} = exports;

test('all required lengths from minimum to maximum are accepted without truncation', () => {
  for (const length of [14, 16, 32, 64, 128]) {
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
  assert.match(PASSWORD_REQUIREMENTS, /14 to 128/);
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

const ordinary = { min_length: 6, max_length: 128, require_categories: false };
test('ordinary server policy accepts categories independently, Unicode and spaces', () => {
  for (const value of [
    'zephyr',
    'ZEPHYR',
    '957284',
    '*?[]{}',
    'a b c d',
    'é'.repeat(6),
    '😀'.repeat(128),
  ]) {
    assert.equal(passwordPolicyErrors(value, { policy: ordinary }).length, 0);
  }
  assert.match(passwordRequirements(ordinary), /6 to 128/);
  assert.match(passwordRequirements(ordinary), /categories are optional/);
  for (const length of [0, 5, 6, 13, 14, 127, 128, 129, 4096]) {
    assert.equal(
      passwordPolicyErrors('z'.repeat(length), { policy: ordinary }).length > 0,
      length < 6 || length > 128,
    );
  }
});

test('both policies reject excessive length, common and invalid Unicode inputs', () => {
  for (const policy of [undefined, ordinary]) {
    assert.match(
      passwordPolicyErrors('Aa1!' + 'x'.repeat(125), { policy }).join(' '),
      /at most 128/,
    );
    for (const value of ['123456', 'password', 'abc123']) {
      assert.match(
        passwordPolicyErrors(value, { policy }).join(' '),
        /commonly used/,
      );
    }
    assert.match(
      passwordPolicyErrors('Aa1!' + '\ud800'.repeat(12), { policy }).join(' '),
      /invalid Unicode/,
    );
  }
  assert.match(passwordPolicyErrors('zephyr').join(' '), /at least 14/);
  assert.match(passwordPolicyErrors('z'.repeat(14)).join(' '), /uppercase/);
});
