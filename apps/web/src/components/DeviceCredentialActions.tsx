import { useRef, useState } from 'react';
import { api, apiErrorMessage } from '../lib/api/client';

/** Revocation is server-side access control, never endpoint removal. */
export default function DeviceCredentialActions({
  deviceId,
  hostname,
  canManage,
  onChanged,
}: {
  deviceId: string;
  hostname: string;
  canManage: boolean;
  onChanged: () => void;
}) {
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [done, setDone] = useState(false);
  const inFlight = useRef(false);
  async function revoke() {
    if (!canManage || !confirming || inFlight.current) return;
    inFlight.current = true;
    setBusy(true);
    setError('');
    try {
      await api.revokeAgentCredential(deviceId);
      setDone(true);
      setConfirming(false);
      onChanged();
    } catch (cause) {
      setError(apiErrorMessage(cause));
    } finally {
      inFlight.current = false;
      setBusy(false);
    }
  }
  return (
    <section
      className="device-sensitive-actions"
      aria-label="Device management actions"
    >
      <h3>Device management actions</h3>
      <p>
        Revoke Token blocks future agent requests. It does not uninstall the
        agent, delete the device or remove its assignment and history.
      </p>
      <p className="ops-hint">
        Credential changes require Super Admin authorization and an MFA-verified
        sign-in within five minutes. If verification has expired, sign in again
        normally before retrying.
      </p>
      {error && <p role="alert">{error}</p>}
      {done && (
        <p role="status">
          Agent credential revoked. Authorized replacement enrollment is
          required to reconnect.
        </p>
      )}
      {canManage ? (
        <>
          {confirming ? (
            <div role="group" aria-label="Confirm token revocation">
              <h4>Revoke Token for {hostname}?</h4>
              <p>
                Heartbeats will be rejected until replacement enrollment
                completes. This action is audited.
              </p>
              <div className="ops-actions">
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => setConfirming(false)}
                >
                  Cancel revocation
                </button>
                <button
                  type="button"
                  className="ops-danger"
                  disabled={busy}
                  onClick={() => void revoke()}
                >
                  {busy ? 'Revoking…' : 'Confirm Revoke Token'}
                </button>
              </div>
            </div>
          ) : (
            <button
              type="button"
              className="ops-danger"
              disabled={done}
              onClick={() => {
                setConfirming(true);
                setError('');
              }}
            >
              Revoke Token
            </button>
          )}
          <p>
            <a
              className="nav-action"
              href={`#/agent-management?device=${encodeURIComponent(deviceId)}`}
            >
              Authorize replacement enrollment for this device →
            </a>
          </p>
          <p className="ops-hint">
            A replacement token rotates the credential only when consumed by the
            authorized endpoint. Issuing it alone does not reconnect the agent.
          </p>
        </>
      ) : (
        <p>Only Super Admin can manage this device's credentials.</p>
      )}
      <h4>Protected removal / tamper code</h4>
      <p>
        Not available in this drawer. Device-bound CLI authorization exists for
        eligible assigned devices in Employee 360, but MSI uninstall enforcement
        and tamper protection are not verified. Safe removal cannot currently be
        verified by this console.
      </p>
    </section>
  );
}
