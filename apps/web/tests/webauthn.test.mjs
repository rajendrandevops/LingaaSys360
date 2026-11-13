import { URL } from 'node:url';
import { atob, btoa } from 'node:buffer';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { runInNewContext } from 'node:vm';
import ts from 'typescript';
const source = readFileSync(
  new URL('../src/lib/webauthn.ts', import.meta.url),
  'utf8',
);
function harness(secure = true, protocol = 'https:') {
  const calls = [];
  const buffer = Uint8Array.from([0, 255, 48]).buffer;
  const credential = {
    id: 'fixture',
    rawId: buffer,
    type: 'public-key',
    response: {
      clientDataJSON: buffer,
      authenticatorData: buffer,
      signature: buffer,
      attestationObject: buffer,
      userHandle: null,
    },
  };
  const { outputText } = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS },
  });
  const exports = {};
  runInNewContext(outputText, {
    exports,
    Uint8Array,
    atob,
    btoa,
    PublicKeyCredential: class {},
    window: { isSecureContext: secure, location: { protocol } },
    navigator: {
      credentials: {
        create: async (o) => {
          calls.push(o);
          return credential;
        },
        get: async (o) => {
          calls.push(o);
          return credential;
        },
      },
    },
  });
  return { exports, calls, buffer };
}
test('passkey encoding preserves binary values without truncation', () => {
  const { exports: api, buffer } = harness();
  assert.deepEqual(
    new Uint8Array(api.decode(api.encode(buffer))),
    new Uint8Array(buffer),
  );
});
test('native registration receives decoded challenge, user and exclusion IDs', async () => {
  const { exports: api, calls } = harness();
  const result = await api.browserCeremony(
    {
      challenge_id: 'fixture',
      publicKey: {
        challenge: 'AP8w',
        user: { id: 'AP8w', name: 'fixture', displayName: 'Fixture' },
        excludeCredentials: [{ id: 'AP8w', type: 'public-key' }],
        authenticatorSelection: { userVerification: 'required' },
      },
    },
    true,
  );
  assert.ok(calls[0].publicKey.challenge instanceof ArrayBuffer);
  assert.ok(calls[0].publicKey.user.id instanceof ArrayBuffer);
  assert.equal(
    calls[0].publicKey.authenticatorSelection.userVerification,
    'required',
  );
  assert.ok(result.response.attestationObject);
  assert.equal(Object.keys(result.response).length, 2);
});
test('native assertion uses allowlist and exports only verifier inputs', async () => {
  const { exports: api, calls } = harness();
  const result = await api.browserCeremony(
    {
      challenge_id: 'fixture',
      publicKey: {
        challenge: 'AP8w',
        allowCredentials: [{ id: 'AP8w', type: 'public-key' }],
        userVerification: 'required',
      },
    },
    false,
  );
  assert.ok(calls[0].publicKey.allowCredentials[0].id instanceof ArrayBuffer);
  assert.equal(result.response.userHandle, null);
  assert.equal(result.type, 'public-key');
});
test('insecure browser context cannot start a passkey ceremony', async () => {
  const { exports: api, calls } = harness(false);
  await assert.rejects(api.browserCeremony({ publicKey: {} }, true), /HTTPS/);
  assert.equal(calls.length, 0);
});

test('HTTP loopback cannot offer passkeys even when Chrome considers it a secure context', async () => {
  const { exports: api, calls } = harness(true, 'http:');
  assert.equal(api.passkeysAvailable(), false);
  await assert.rejects(api.browserCeremony({ publicKey: {} }, true), /HTTPS/);
  assert.equal(calls.length, 0);
});
