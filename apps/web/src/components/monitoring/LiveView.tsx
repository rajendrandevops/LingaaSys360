import { useEffect, useRef, useState } from 'react';
import { api, type DeviceDirectory } from '../../lib/api/client';
import type { LiveSession, MonitoringClient } from '../../lib/api/monitoring';
import {
  monitoringError,
  shouldRegenerateRequestId,
  timestamp,
  uuidPattern,
} from '../../lib/monitoring';
import { Dialog, Pager, useFocusError } from './shared';

export default function LiveView({
  client,
  canRequest,
}: {
  client: MonitoringClient;
  canRequest: boolean;
}) {
  const context = new URLSearchParams(window.location.hash.split('?')[1] ?? '');
  const [deviceId, setDeviceId] = useState(context.get('device') ?? '');
  const [purpose, setPurpose] = useState('');
  const [confirmed, setConfirmed] = useState(false);
  const [query, setQuery] = useState('');
  const [devicePage, setDevicePage] = useState(1);
  const [devices, setDevices] = useState<DeviceDirectory | null>(null);
  const [deviceError, setDeviceError] = useState('');
  const [loadingDevices, setLoadingDevices] = useState(false);
  const [lookup, setLookup] = useState('');
  const [session, setSession] = useState<LiveSession | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [now, setNow] = useState(Date.now());
  const [action, setAction] = useState<'approve' | 'deny' | 'end' | null>(null);
  const requestId = useRef({ key: '', id: '' });
  const lock = useRef(false);
  const mounted = useRef(true);
  const errorRef = useFocusError(error);
  const employee = context.get('employee') ?? '';
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);
  useEffect(() => {
    if (!canRequest) return;
    let active = true;
    setLoadingDevices(true);
    setDeviceError('');
    const timer = window.setTimeout(() => {
      if (employee && !uuidPattern.test(employee)) {
        setDeviceError('The bookmarked employee identity is invalid.');
        setLoadingDevices(false);
        return;
      }
      api
        .deviceDirectory({
          q: query,
          page: devicePage,
          ...(employee ? { employeeId: employee } : {}),
        })
        .then((value) => {
          if (active) setDevices(value);
        })
        .catch((reason) => {
          if (active) {
            setDevices(null);
            setDeviceError(monitoringError(reason));
          }
        })
        .finally(() => {
          if (active) setLoadingDevices(false);
        });
    }, 180);
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [canRequest, query, devicePage, employee]);
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, []);
  async function run(operation: () => Promise<LiveSession | undefined | void>) {
    if (lock.current) return;
    lock.current = true;
    setBusy(true);
    setError('');
    try {
      const value = await operation();
      if (mounted.current && value) {
        setSession(value);
        setLookup(value.id);
      }
      if (mounted.current) setAction(null);
    } catch (reason) {
      if (mounted.current) setError(monitoringError(reason));
    } finally {
      lock.current = false;
      if (mounted.current) setBusy(false);
    }
  }
  const effectiveState =
    session?.state === 'pending_consent' &&
    Date.parse(session.expires_at) <= now
      ? 'expired'
      : session?.state;
  if (!canRequest)
    return (
      <section className="ops-empty">
        <h2>Live View management is restricted</h2>
        <p>
          Only an authorized Super Admin can request or manage sessions.
          Streaming and endpoint consent transport are not implemented.
        </p>
      </section>
    );
  return (
    <>
      <section className="product-callout">
        <strong>Session management only — streaming unavailable</strong>
        <p>
          Requests expire after five minutes. Operator approval cannot
          substitute for the endpoint user’s consent. No video, remote control
          or background capture is available.
        </p>
      </section>
      <section className="ops-panel">
        <h2>Request an authorized session</h2>
        <label className="monitoring-sort">
          Search enrolled devices
          <input
            type="search"
            maxLength={120}
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setDevicePage(1);
            }}
          />
        </label>
        {loadingDevices ? (
          <p role="status">Finding devices…</p>
        ) : deviceError ? (
          <p role="alert" className="ops-error">
            {deviceError}
          </p>
        ) : (
          devices && (
            <>
              <label className="monitoring-sort">
                Select device
                <select
                  aria-label="Select device"
                  value={
                    devices.items.some((d) => d.id === deviceId) ? deviceId : ''
                  }
                  onChange={(e) => setDeviceId(e.target.value)}
                >
                  <option value="">Choose an authorized device</option>
                  {devices.items.map((d) => (
                    <option key={d.id} value={d.id}>
                      {d.hostname} · {d.connection_status}
                      {d.employee_id ? '' : ' · unassigned'}
                    </option>
                  ))}
                </select>
              </label>
              <Pager
                page={devicePage}
                total={devices.total}
                size={devices.page_size}
                setPage={setDevicePage}
                busy={loadingDevices}
                label="Live View devices"
              />
            </>
          )
        )}
        <form
          className="monitoring-form"
          onSubmit={(event) => {
            event.preventDefault();
            if (
              !uuidPattern.test(deviceId) ||
              purpose.trim().length < 5 ||
              !confirmed
            ) {
              setError(
                'Choose a valid device, enter a purpose of at least five characters and confirm authorization.',
              );
              return;
            }
            const key = `${deviceId}:${purpose.trim()}`;
            if (
              shouldRegenerateRequestId(
                requestId.current.key,
                key,
                effectiveState,
              )
            )
              requestId.current = { key, id: crypto.randomUUID() };
            void run(() =>
              client.requestLive({
                device_id: deviceId,
                purpose: purpose.trim(),
                request_id: requestId.current.id,
              }),
            );
          }}
        >
          <label>
            Device UUID
            <input
              required
              disabled={busy}
              value={deviceId}
              onChange={(e) => setDeviceId(e.target.value)}
            />
          </label>
          <label>
            Session purpose
            <textarea
              aria-label="Session purpose"
              required
              minLength={5}
              maxLength={500}
              disabled={busy}
              value={purpose}
              onChange={(e) => setPurpose(e.target.value)}
            />
          </label>
          <label className="ops-check">
            <input
              type="checkbox"
              checked={confirmed}
              disabled={busy}
              onChange={(e) => setConfirmed(e.target.checked)}
            />
            I am authorized to request this session; endpoint consent is still
            required.
          </label>
          <div className="ops-actions">
            <button
              className="ops-primary"
              disabled={busy || !confirmed}
              aria-busy={busy}
            >
              Request session
            </button>
          </div>
        </form>
      </section>
      <section className="ops-panel">
        <h2>Session status</h2>
        <form
          className="ops-filters"
          onSubmit={(event) => {
            event.preventDefault();
            if (!uuidPattern.test(lookup)) {
              setError('Enter a valid session UUID.');
              return;
            }
            void run(() => client.live(lookup));
          }}
        >
          <label>
            Session UUID
            <input
              value={lookup}
              disabled={busy}
              required
              onChange={(e) => setLookup(e.target.value)}
            />
          </label>
          <div className="ops-actions">
            <button disabled={busy}>Load session</button>
          </div>
        </form>
        <p className="ops-hint">
          There is no session-list API. Open a known authorized session UUID or
          request a new session.
        </p>
        {session && (
          <>
            <dl className="monitoring-details">
              <dt>State</dt>
              <dd role="status">{effectiveState}</dd>
              <dt>Session</dt>
              <dd>{session.id}</dd>
              <dt>Device</dt>
              <dd>{session.device_id}</dd>
              <dt>Department</dt>
              <dd>{session.department_id}</dd>
              <dt>Requested by</dt>
              <dd>{session.requester_id}</dd>
              <dt>Purpose</dt>
              <dd>{session.purpose}</dd>
              <dt>Operator approval</dt>
              <dd>
                {session.operator_approved
                  ? 'Approved — endpoint consent still unavailable'
                  : 'Required'}
              </dd>
              <dt>Endpoint consent</dt>
              <dd>Not implemented</dd>
              <dt>Streaming</dt>
              <dd>Not implemented</dd>
              <dt>Hard expiry</dt>
              <dd>
                {timestamp(session.expires_at)}
                {effectiveState === 'pending_consent'
                  ? ` (${Math.max(0, Math.ceil((Date.parse(session.expires_at) - now) / 1000))} seconds remaining)`
                  : ''}
              </dd>
              <dt>Ended</dt>
              <dd>
                {timestamp(session.ended_at)}
                {session.end_reason ? ` · ${session.end_reason}` : ''}
              </dd>
            </dl>
            <div className="ops-actions">
              <button
                disabled={busy}
                onClick={() => void run(() => client.live(session.id))}
              >
                Refresh session status
              </button>
              {effectiveState === 'pending_consent' && (
                <>
                  {!session.operator_approved && (
                    <button
                      disabled={busy}
                      onClick={() => setAction('approve')}
                    >
                      Approve request
                    </button>
                  )}
                  <button disabled={busy} onClick={() => setAction('deny')}>
                    Withdraw consent
                  </button>
                  <button disabled={busy} onClick={() => setAction('end')}>
                    End session
                  </button>
                </>
              )}
            </div>
          </>
        )}
        {error && !action && (
          <p ref={errorRef} tabIndex={-1} role="alert" className="ops-error">
            {error}
          </p>
        )}
      </section>
      {action && session && (
        <Dialog
          title={
            action === 'approve'
              ? 'Approve session request'
              : action === 'deny'
                ? 'Withdraw session consent'
                : 'End authorized session'
          }
          busy={busy}
          onClose={() => setAction(null)}
        >
          <p>
            {action === 'approve'
              ? 'Record operator approval? Fresh MFA is required. This does not grant endpoint consent or enable streaming.'
              : 'Terminate this pending request? No streaming has begun.'}
          </p>
          <div className="ops-actions">
            <button disabled={busy} onClick={() => setAction(null)}>
              Cancel
            </button>
            <button
              className="ops-primary"
              disabled={busy}
              onClick={() =>
                void run(async () => {
                  if (action === 'approve')
                    return client.approveLive(session.id);
                  if (action === 'deny') return client.denyLive(session.id);
                  await client.endLive(session.id);
                  return client.live(session.id);
                })
              }
            >
              Confirm{' '}
              {action === 'approve'
                ? 'approval'
                : action === 'deny'
                  ? 'withdrawal'
                  : 'termination'}
            </button>
          </div>
          {error && (
            <p role="alert" className="ops-error">
              {error}
            </p>
          )}
        </Dialog>
      )}
    </>
  );
}
