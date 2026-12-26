import { useEffect, useRef, useState, type FormEvent } from 'react';
import {
  api,
  apiErrorMessage,
  type EmailConfiguration,
} from '../lib/api/client';

function configurationDraft(config: EmailConfiguration) {
  return {
    host: config.host,
    port: String(config.port),
    security_mode: config.security_mode,
    sender_address: config.sender_address,
    sender_display_name: config.sender_display_name,
    auth_username: '',
    password: '',
    test_recipient: config.test_recipient ?? '',
    timeout_seconds: String(config.timeout_seconds),
    is_enabled: config.is_enabled,
    use_auth: config.authentication_configured,
  };
}

export default function EmailTransportForm({
  config,
  canConfigure,
  onSaved,
}: {
  config: EmailConfiguration | null;
  canConfigure: boolean;
  onSaved: () => void;
}) {
  const [draft, setDraft] = useState({
    host: '',
    port: '587',
    security_mode: 'starttls',
    sender_address: '',
    sender_display_name: '',
    auth_username: '',
    password: '',
    test_recipient: '',
    timeout_seconds: '10',
    is_enabled: false,
    use_auth: false,
  });
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  const inFlight = useRef(false);
  useEffect(() => {
    if (!config) return;
    setDraft(configurationDraft(config));
  }, [config]);
  async function save(event: FormEvent) {
    event.preventDefault();
    if (!canConfigure || inFlight.current || !config) return;
    setMessage('');
    setError('');
    if (
      !draft.host.trim() ||
      !draft.sender_address.trim() ||
      (draft.use_auth && !draft.auth_username.trim())
    ) {
      setError(
        'Enter the host, sender and authentication username when authentication is selected. Existing usernames must be re-entered privately.',
      );
      return;
    }
    if (
      !window.confirm(
        'Save this email transport configuration? Existing authentication dependencies remain protected by the server. No test email is sent by saving.',
      )
    )
      return;
    inFlight.current = true;
    setBusy(true);
    setError('');
    setMessage('');
    try {
      await api.saveEmailConfiguration({
        host: draft.host.trim(),
        port: Number(draft.port),
        security_mode: draft.security_mode,
        sender_address: draft.sender_address.trim(),
        sender_display_name: draft.sender_display_name.trim(),
        auth_username: draft.use_auth ? draft.auth_username.trim() : null,
        password: draft.password || null,
        test_recipient: draft.test_recipient.trim() || null,
        timeout_seconds: Number(draft.timeout_seconds),
        is_enabled: draft.is_enabled,
      });
      setDraft((value) => ({ ...value, password: '', auth_username: '' }));
      setMessage(
        'Email transport saved. Alert delivery and email MFA remain unavailable.',
      );
      onSaved();
    } catch (reason) {
      setError(apiErrorMessage(reason));
    } finally {
      inFlight.current = false;
      setBusy(false);
    }
  }
  async function test() {
    if (!canConfigure || inFlight.current || !config) return;
    setMessage('');
    setError('');
    if (!draft.test_recipient.trim()) {
      setError('Enter an explicitly authorized test recipient.');
      return;
    }
    if (
      !window.confirm(
        `Send a test email using the saved configuration to ${draft.test_recipient.trim()}?`,
      )
    )
      return;
    inFlight.current = true;
    setBusy(true);
    setError('');
    setMessage('');
    try {
      await api.testEmailConfiguration(draft.test_recipient.trim());
      setMessage('Test request succeeded.');
      onSaved();
    } catch (reason) {
      setError(apiErrorMessage(reason));
    } finally {
      inFlight.current = false;
      setBusy(false);
    }
  }
  return (
    <form
      className="product-form"
      onSubmit={save}
      aria-busy={busy}
      onChange={() => {
        if (!inFlight.current) {
          setError('');
          setMessage('');
        }
      }}
    >
      <h3>Email transport configuration</h3>
      <p>
        Saving is explicit and requires fresh MFA. A blank password preserves
        the stored secret; it is never returned. Tests use the saved
        configuration and send only after recipient confirmation.
      </p>
      {!canConfigure && (
        <p>You have view-only access to email transport configuration.</p>
      )}
      <fieldset
        className="product-form"
        disabled={!canConfigure || busy || !config}
      >
        <label>
          SMTP host
          <input
            value={draft.host}
            onChange={(event) =>
              setDraft({ ...draft, host: event.target.value })
            }
            maxLength={255}
            required
          />
        </label>
        <label>
          SMTP port
          <input
            type="number"
            min={1}
            max={65535}
            value={draft.port}
            onChange={(event) =>
              setDraft({ ...draft, port: event.target.value })
            }
          />
        </label>
        <label>
          Transport encryption
          <select
            aria-label="Transport encryption"
            value={draft.security_mode}
            onChange={(event) =>
              setDraft({ ...draft, security_mode: event.target.value })
            }
          >
            <option value="starttls">STARTTLS</option>
            <option value="tls">TLS</option>
            {draft.security_mode === 'none' && (
              <option value="none" disabled>
                Unencrypted configuration (choose TLS before saving)
              </option>
            )}
          </select>
        </label>
        <label>
          Sender email
          <input
            type="email"
            value={draft.sender_address}
            onChange={(event) =>
              setDraft({ ...draft, sender_address: event.target.value })
            }
            required
          />
        </label>
        <label>
          Sender display name
          <input
            value={draft.sender_display_name}
            onChange={(event) =>
              setDraft({ ...draft, sender_display_name: event.target.value })
            }
            maxLength={160}
          />
        </label>
        <label className="ops-check">
          <input
            type="checkbox"
            checked={draft.use_auth}
            onChange={(event) =>
              setDraft({
                ...draft,
                use_auth: event.target.checked,
                auth_username: '',
                password: '',
              })
            }
          />
          Use SMTP authentication
        </label>
        {draft.use_auth && (
          <>
            <label>
              Authentication username
              <input
                autoComplete="off"
                value={draft.auth_username}
                onChange={(event) =>
                  setDraft({ ...draft, auth_username: event.target.value })
                }
                maxLength={320}
              />
            </label>
            <label>
              New SMTP password (optional)
              <input
                type="password"
                autoComplete="new-password"
                value={draft.password}
                onChange={(event) =>
                  setDraft({ ...draft, password: event.target.value })
                }
                maxLength={500}
              />
            </label>
          </>
        )}
        <label>
          Timeout (seconds)
          <input
            type="number"
            min={3}
            max={60}
            value={draft.timeout_seconds}
            onChange={(event) =>
              setDraft({ ...draft, timeout_seconds: event.target.value })
            }
          />
        </label>
        <label className="ops-check">
          <input
            type="checkbox"
            checked={draft.is_enabled}
            onChange={(event) =>
              setDraft({ ...draft, is_enabled: event.target.checked })
            }
          />
          Enable this transport
        </label>
        <label>
          Authorized test recipient
          <input
            type="email"
            value={draft.test_recipient}
            onChange={(event) =>
              setDraft({ ...draft, test_recipient: event.target.value })
            }
          />
        </label>
        <div className="ops-actions">
          <button
            className="ops-primary"
            disabled={!['tls', 'starttls'].includes(draft.security_mode)}
          >
            {busy ? 'Working...' : 'Save email transport'}
          </button>
          <button type="button" onClick={() => void test()}>
            Send confirmed test email
          </button>
          <button
            type="button"
            onClick={() => {
              if (!config || inFlight.current) return;
              setDraft(configurationDraft(config));
              setError('');
              setMessage('');
            }}
          >
            Cancel email edits
          </button>
        </div>
      </fieldset>
      {error && <p role="alert">{error}</p>}
      {message && <p role="status">{message}</p>}
    </form>
  );
}
