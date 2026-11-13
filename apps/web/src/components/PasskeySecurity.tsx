import { Icon } from './ui';
import { useEffect, useState } from 'react';
import QRCode from 'qrcode';
import { api, apiErrorMessage, clearAccessToken } from '../lib/api/client';
import { browserCeremony, passkeysAvailable } from '../lib/webauthn';

/** Capability-aware presentation; server verification remains authoritative. */
export default function PasskeySecurity({
  method,
  onSessionsRevoked,
}: {
  method: string | null | undefined;
  onSessionsRevoked: (codes: string[]) => void;
}) {
  const [enabled, setEnabled] = useState<boolean | null>(null);
  const [capabilityError, setCapabilityError] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [busy, setBusy] = useState(false);
  const [code, setCode] = useState('');
  const [recovery, setRecovery] = useState(false);
  const [error, setError] = useState('');
  const [qr, setQr] = useState('');
  const [codes, setCodes] = useState<string[]>([]);
  useEffect(() => {
    let active = true;
    setCapabilityError(false);
    setEnabled(null);
    void api
      .twoFactorMethods()
      .then((result) => {
        if (active) setEnabled(result.webauthn);
      })
      .catch(() => {
        if (active) setCapabilityError(true);
      });
    return () => {
      active = false;
    };
  }, [attempt]);
  const heading =
    method === 'webauthn'
      ? 'Current method: Passkey / Security Key'
      : 'Alternative method: Passkey / Security Key';
  if (enabled !== true || !method)
    return (
      <section
        className="product-callout mfa-method"
        aria-label="Passkey security"
      >
        <span className="method-symbol method-symbol--key" aria-hidden="true">
          <Icon name="lock" />
        </span>
        <h3>{heading}</h3>
        <p>
          Verify using a compatible phone, security key or built-in
          authenticator.
        </p>
        {capabilityError ? (
          <>
            <p role="status">
              Availability could not be checked. Your current method is
              unchanged.
            </p>
            <button
              type="button"
              onClick={() => setAttempt((value) => value + 1)}
            >
              Retry availability check
            </button>
          </>
        ) : (
          <p role="status">
            {enabled === null
              ? 'Checking availability...'
              : enabled === false
                ? 'Disabled by rollout configuration. Available only after approved WebAuthn rollout.'
                : 'Not configured. Verify an authenticator app first, then switch methods here.'}
          </p>
        )}
        {enabled === false && (
          <details className="passkey-readiness">
            <summary>Requirements for availability</summary>
            <p>
              Your IT administrator must approve rollout, the required database
              migration, HTTPS and matching RP/origin configuration, then
              validate a physical authenticator. A phone QR option is supplied
              by compatible browsers, not by this application.
            </p>
          </details>
        )}
        {method === 'webauthn' && enabled === false && (
          <p>
            Passkey sign-in is unavailable while rollout is disabled. Contact
            your IT administrator for supported recovery.
          </p>
        )}
      </section>
    );
  async function currentProof() {
    if (method === 'webauthn' && !recovery) {
      const options = await api.passkeyProofOptions();
      return api.passkeyProofVerify(
        options.challenge_id,
        await browserCeremony(options, false),
      );
    }
    return api.passkeyProof(code.trim().toUpperCase());
  }
  async function replace(totp: boolean) {
    setBusy(true);
    setError('');
    try {
      const proof = await currentProof();
      setCode('');
      if (totp) {
        const setup = await api.passkeySwitchTotp(proof.proof_id);
        setQr(
          await QRCode.toDataURL(setup.otpauth_uri, { width: 240, margin: 2 }),
        );
      } else {
        const options = await api.passkeyRegisterOptions(proof.proof_id);
        const credential = await browserCeremony(options, true);
        const result = await api.passkeyRegisterVerify(
          options.challenge_id,
          credential,
        );
        onSessionsRevoked(result.recovery_codes);
      }
    } catch (cause) {
      setError(apiErrorMessage(cause));
    } finally {
      setBusy(false);
    }
  }
  async function finishTotp() {
    setBusy(true);
    setError('');
    try {
      const result = await api.verifyTotp(code);
      setCode('');
      setQr('');
      setCodes(result.recovery_codes);
      await api.logout();
      onSessionsRevoked(result.recovery_codes);
    } catch (cause) {
      setError(apiErrorMessage(cause));
    } finally {
      setBusy(false);
    }
  }
  function downloadCodes() {
    const url = URL.createObjectURL(
      new Blob([codes.join('\n')], { type: 'text/plain' }),
    );
    const link = document.createElement('a');
    link.href = url;
    link.download = 'lingaasys360-recovery-codes.txt';
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  return (
    <section
      className="product-callout mfa-method"
      aria-label="Passkey security"
    >
      <h3>{heading}</h3>
      <p className="mfa-proof-note">
        Password remains required. Sign in within the last five minutes and
        verify your current method before replacing it. Your existing method
        stays active until verification succeeds. Save new recovery codes
        privately; previous codes and sessions will be revoked.
      </p>
      {codes.length ? (
        <>
          <h4>Save your new recovery codes privately</h4>
          <p>
            These are shown once. Store the downloaded file securely and do not
            share it.
          </p>
          <button type="button" onClick={downloadCodes}>
            Download recovery codes
          </button>
          <button
            type="button"
            onClick={() => {
              setCodes([]);
              clearAccessToken();
              window.location.hash = '#/login';
            }}
          >
            I saved my codes — sign in again
          </button>
        </>
      ) : (
        <>
          {qr ? (
            <>
              <p role="status">
                Enrollment in progress. Your current method remains active until
                verification succeeds. This QR sets up a TOTP authenticator app;
                it is not a browser passkey pairing QR.
              </p>
              <img
                src={qr}
                alt="Replacement authenticator enrollment QR code"
                width={240}
                height={240}
              />
              <label>
                New authenticator code
                <input
                  value={code}
                  inputMode="numeric"
                  autoComplete="one-time-code"
                  onChange={(e) =>
                    setCode(e.target.value.replace(/\D/g, '').slice(0, 6))
                  }
                />
              </label>
              <button
                type="button"
                disabled={busy || code.length !== 6}
                onClick={() => void finishTotp()}
              >
                Verify replacement authenticator
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={() => {
                  setBusy(true);
                  void api
                    .cancelTotp()
                    .then(() => {
                      setQr('');
                      setCode('');
                    })
                    .catch((e) => setError(apiErrorMessage(e)))
                    .finally(() => setBusy(false));
                }}
              >
                Cancel replacement
              </button>
            </>
          ) : (
            <>
              {method === 'webauthn' && (
                <label className="ops-check">
                  <input
                    type="checkbox"
                    checked={recovery}
                    onChange={(e) => {
                      setRecovery(e.target.checked);
                      setCode('');
                    }}
                  />
                  Use a recovery code instead of my current passkey
                </label>
              )}
              {(method !== 'webauthn' || recovery) && (
                <label>
                  Current authenticator or unused recovery code
                  <input
                    value={code}
                    autoComplete="one-time-code"
                    onChange={(e) => setCode(e.target.value)}
                    maxLength={32}
                  />
                </label>
              )}
              <div className="ops-actions">
                <button
                  type="button"
                  className="ops-primary"
                  disabled={busy || !passkeysAvailable()}
                  onClick={() => void replace(false)}
                >
                  {busy
                    ? 'Verifying…'
                    : method === 'webauthn'
                      ? 'Replace passkey'
                      : 'Switch to passkey'}
                </button>
                {method === 'webauthn' && (
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void replace(true)}
                  >
                    Switch to Authenticator App
                  </button>
                )}
              </div>
              <p>
                Your browser controls passkey prompts and any supported
                phone-pairing QR. The authenticator-app (TOTP) setup QR in
                Settings is separate.
              </p>
              {!passkeysAvailable() && (
                <p>Passkeys require HTTPS and a compatible browser.</p>
              )}
            </>
          )}
        </>
      )}
      {error && (
        <p className="ops-error" role="alert">
          Verification failed: {error}
        </p>
      )}
    </section>
  );
}
