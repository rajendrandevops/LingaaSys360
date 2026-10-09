import QRCode from 'qrcode';
import { useEffect, useState, type FormEvent, type Ref } from 'react';
import {
  api,
  apiErrorMessage,
  assetUrl,
  type AdminUser,
  type EmailConfiguration,
} from '../lib/api/client';
import { useToast } from './Toast';
import './operations.css';
type Section =
  | 'organization'
  | 'branding'
  | 'security'
  | 'privacy'
  | 'agent'
  | 'notifications'
  | 'retention';
const sections: { id: Section; label: string }[] = [
  { id: 'organization', label: 'Organization' },
  { id: 'branding', label: 'Branding' },
  { id: 'security', label: 'Security' },
  { id: 'privacy', label: 'Monitoring & Privacy' },
  { id: 'agent', label: 'Agent' },
  { id: 'notifications', label: 'Notifications' },
  { id: 'retention', label: 'Data & Retention' },
];
function requestedSection(): Section {
  const value = new URLSearchParams(
    window.location.hash.split('?')[1] ?? '',
  ).get('section');
  return sections.some((item) => item.id === value)
    ? (value as Section)
    : 'organization';
}
export default function Settings({
  headingRef,
  currentUser,
  logo,
  onLogoChange,
  onOrganizationNameChange,
  theme,
  onThemeChange,
}: {
  headingRef: Ref<HTMLHeadingElement>;
  currentUser: AdminUser | null;
  logo: string | null;
  onLogoChange: (logo: string | null) => void;
  onOrganizationNameChange: (name: string) => void;
  theme: 'light' | 'dark';
  onThemeChange: (theme: 'light' | 'dark') => void;
}) {
  const [section, setSection] = useState<Section>(requestedSection);
  const can = (permission: string) =>
    Boolean(
      currentUser?.is_super_admin ||
      currentUser?.permissions.includes(permission),
    );
  const canSee = (item: Section) => {
    if (item === 'security') return true;
    if (item === 'branding') return Boolean(currentUser?.is_super_admin);
    if (item === 'notifications') return can('notification_settings:view');
    if (item === 'agent') return can('agents:view');
    return can('organization_settings:view');
  };
  const [organization, setOrganization] = useState({
    name: '',
    contactEmail: '',
    timezone: 'Asia/Kolkata',
  });
  const [security, setSecurity] = useState({
    timeout: '15',
    customTimeout: '45',
    passwordExpiry: '90',
    factorState: 'Not configured' as
      | 'Not configured'
      | 'Setup incomplete'
      | 'Verification required'
      | 'Enabled',
    factorMethod: '' as '' | 'Authenticator App',
    factorCode: '',
  });
  const [securityBusy, setSecurityBusy] = useState(false);
  const [totpQr, setTotpQr] = useState('');
  const [recoveryCodes, setRecoveryCodes] = useState<string[]>([]);
  const [disableTotpRequested, setDisableTotpRequested] = useState(false);
  const [disableTotpCode, setDisableTotpCode] = useState('');
  const [privacy, setPrivacy] = useState({
    monitoring: false,
    screenshots: false,
    domainMonitoring: false,
    usbMonitoring: false,
    retention: '90',
  });
  const [logoError, setLogoError] = useState('');
  const [emailConfig, setEmailConfig] = useState<EmailConfiguration | null>(
    null,
  );
  const notify = useToast();
  useEffect(() => {
    const onHash = () => setSection(requestedSection());
    window.addEventListener('hashchange', onHash);
    return () => window.removeEventListener('hashchange', onHash);
  }, []);
  useEffect(() => {
    let current = true;
    if (
      (section === 'organization' && can('organization_settings:view')) ||
      (section === 'branding' && canSee('branding'))
    ) {
      api
        .organization()
        .then((profile) => {
          if (!current) return;
          setOrganization({
            name: profile.name,
            contactEmail: profile.contact_email ?? '',
            timezone: profile.timezone,
          });
        })
        .catch((error) => current && notify(apiErrorMessage(error), 'error'));
    }
    if (section === 'privacy' && can('organization_settings:view')) {
      api
        .privacy()
        .then((saved) => {
          if (!current) return;
          setPrivacy({
            monitoring: Boolean(saved.monitoring_enabled),
            screenshots: Boolean(saved.screenshots_enabled),
            domainMonitoring: Boolean(saved.domains_enabled),
            usbMonitoring: Boolean(saved.usb_enabled),
            retention: String(saved.retention_days ?? 90),
          });
        })
        .catch((error) => current && notify(apiErrorMessage(error), 'error'));
    }
    if (section === 'notifications' && can('notification_settings:view')) {
      api
        .emailConfiguration()
        .then((saved) => {
          if (current) setEmailConfig(saved);
        })
        .catch((error) => current && notify(apiErrorMessage(error), 'error'));
    }
    return () => {
      current = false;
    };
  }, [notify, section, currentUser]);
  async function upload(file?: File) {
    if (!file) return;
    if (file.size > 5 * 1024 * 1024) {
      setLogoError('Logo exceeds 5 MB.');
      return;
    }
    if (!['image/png', 'image/jpeg', 'image/webp'].includes(file.type)) {
      setLogoError('Choose a PNG, JPEG, or WEBP image.');
      return;
    }
    try {
      const profile = await api.uploadLogo(file);
      onLogoChange(
        profile.logo_url
          ? assetUrl(profile.logo_url) +
              '?v=' +
              encodeURIComponent(profile.updated_at)
          : null,
      );
      setLogoError('');
      notify('Branding saved securely for all authorized sessions.');
    } catch (error) {
      setLogoError(apiErrorMessage(error));
    }
  }
  async function removeLogo() {
    try {
      await api.deleteLogo();
      onLogoChange(null);
      notify('Default branding restored.');
    } catch (error) {
      notify(apiErrorMessage(error), 'error');
    }
  }
  async function saveOrganization(event: FormEvent) {
    event.preventDefault();
    if (
      organization.name.trim().length < 2 ||
      (organization.contactEmail &&
        !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(organization.contactEmail))
    ) {
      notify('Enter an organization name and a valid optional email.', 'error');
      return;
    }
    try {
      const saved = await api.saveOrganization({
        name: organization.name.trim(),
        contact_email: organization.contactEmail.trim() || null,
        timezone: organization.timezone,
      });
      setOrganization({
        name: saved.name,
        contactEmail: saved.contact_email ?? '',
        timezone: saved.timezone,
      });
      onOrganizationNameChange(saved.name);
      notify('Organization settings saved to the server.');
    } catch (error) {
      notify(apiErrorMessage(error), 'error');
    }
  }
  function totpStatusLabel(
    status: 'not_configured' | 'verification_required' | 'enabled',
  ) {
    if (status === 'enabled') return 'Enabled';
    if (status === 'verification_required') return 'Setup incomplete';
    return 'Not configured';
  }

  useEffect(() => {
    if (section !== 'security') return;
    let current = true;
    if (can('security_settings:view'))
      api
        .securitySettings()
        .then((saved) => {
          if (!current) return;
          setSecurity((value) => ({
            ...value,
            timeout: String(saved.session_timeout_minutes),
            passwordExpiry: String(saved.password_expiry_days),
          }));
        })
        .catch((error) => {
          if (current) notify(apiErrorMessage(error), 'error');
        });
    api
      .totpStatus()
      .then((status) => {
        if (!current) return;
        setSecurity((value) => ({
          ...value,
          factorState: totpStatusLabel(status.status),
          factorMethod:
            status.status === 'not_configured' ? '' : 'Authenticator App',
          factorCode:
            status.status === 'verification_required' ? '' : value.factorCode,
        }));
      })
      .catch((error) => {
        if (current) notify(apiErrorMessage(error), 'error');
      });
    return () => {
      current = false;
    };
  }, [notify, section, currentUser]);

  async function startAuthenticatorSetup() {
    setSecurityBusy(true);
    setRecoveryCodes([]);
    setDisableTotpRequested(false);
    setDisableTotpCode('');
    try {
      const setup = await api.startTotp();
      const qr = await QRCode.toDataURL(setup.otpauth_uri, {
        width: 224,
        margin: 2,
        color: { dark: '#102731', light: '#ffffff' },
      });
      setTotpQr(qr);
      setSecurity((value) => ({
        ...value,
        factorState: 'Verification required',
        factorMethod: 'Authenticator App',
        factorCode: '',
      }));
      notify(
        'Authenticator QR code generated. Scan it, then enter the six-digit code.',
      );
    } catch (error) {
      notify(apiErrorMessage(error), 'error');
    } finally {
      setSecurityBusy(false);
    }
  }

  async function cancelAuthenticatorSetup() {
    setSecurityBusy(true);
    try {
      await api.cancelTotp();
      setTotpQr('');
      setRecoveryCodes([]);
      setSecurity((value) => ({
        ...value,
        factorState: 'Not configured',
        factorMethod: '',
        factorCode: '',
      }));
      notify('Authenticator setup canceled.');
    } catch (error) {
      notify(apiErrorMessage(error), 'error');
    } finally {
      setSecurityBusy(false);
    }
  }

  async function verifyAuthenticatorSetup() {
    if (!/^\d{6}$/.test(security.factorCode)) {
      notify('Enter the six-digit code from your authenticator app.', 'error');
      return;
    }
    setSecurityBusy(true);
    try {
      const result = await api.verifyTotp(security.factorCode);
      setRecoveryCodes(result.recovery_codes);
      setSecurity((value) => ({
        ...value,
        factorState: 'Enabled',
        factorMethod: 'Authenticator App',
        factorCode: '',
      }));
      setTotpQr('');
      notify('Authenticator app setup verified. Save the recovery codes now.');
    } catch (error) {
      notify(apiErrorMessage(error), 'error');
    } finally {
      setSecurityBusy(false);
    }
  }

  async function disableAuthenticatorApp() {
    if (!/^\d{6}$/.test(disableTotpCode)) {
      notify('Enter the current six-digit authenticator code.', 'error');
      return;
    }
    setSecurityBusy(true);
    try {
      await api.disableTotp(disableTotpCode);
      setDisableTotpRequested(false);
      setDisableTotpCode('');
      setTotpQr('');
      setRecoveryCodes([]);
      setSecurity((value) => ({
        ...value,
        factorState: 'Not configured',
        factorMethod: '',
        factorCode: '',
      }));
      notify(
        'Authenticator App disabled. You can enable a new second factor from Security settings when ready.',
      );
    } catch (error) {
      notify(apiErrorMessage(error), 'error');
    } finally {
      setSecurityBusy(false);
    }
  }

  const timeout =
    security.timeout === 'custom' ? security.customTimeout : security.timeout;
  return (
    <div className="ops">
      <div className="ops__heading">
        <div>
          <p className="page__eyebrow">ADMINISTRATION / SETTINGS</p>
          <h1 ref={headingRef} tabIndex={-1}>
            Settings
          </h1>
          <p className="page__description">
            Organization, security, and privacy configuration persisted by the
            local administration API.
          </p>
        </div>
      </div>
      <div className="product-settings">
        <nav className="product-settings__nav" aria-label="Settings sections">
          {sections
            .filter((item) => canSee(item.id))
            .map((item) => (
              <a
                key={item.id}
                href={`#/settings?section=${item.id}`}
                aria-current={section === item.id ? 'page' : undefined}
              >
                {item.label}
              </a>
            ))}
        </nav>
        <section className="ops-panel product-settings__content">
          {!canSee(section) && (
            <p role="alert">
              This settings section is unavailable to your role.
            </p>
          )}
          {section === 'organization' && canSee('organization') && (
            <form className="product-form" onSubmit={saveOrganization}>
              <h2>Organization Profile</h2>
              <label>
                Organization Name
                <input
                  value={organization.name}
                  onChange={(event) =>
                    setOrganization({
                      ...organization,
                      name: event.target.value,
                    })
                  }
                  placeholder="Enter organization name"
                />
              </label>
              <label>
                Contact Email
                <input
                  type="email"
                  value={organization.contactEmail}
                  onChange={(event) =>
                    setOrganization({
                      ...organization,
                      contactEmail: event.target.value,
                    })
                  }
                />
              </label>
              <label>
                Timezone
                <select
                  value={organization.timezone}
                  onChange={(event) =>
                    setOrganization({
                      ...organization,
                      timezone: event.target.value,
                    })
                  }
                >
                  <option>Asia/Kolkata</option>
                </select>
              </label>
              <label>
                Appearance
                <select
                  value={theme}
                  onChange={(event) =>
                    onThemeChange(event.target.value as 'light' | 'dark')
                  }
                >
                  <option value="light">Light</option>
                  <option value="dark">Dark</option>
                </select>
              </label>
              <button className="ops-primary">Save Settings</button>
            </form>
          )}
          {section === 'branding' && canSee('branding') && (
            <div className="product-form">
              <h2>Branding</h2>
              <p>Use a logo in the sidebar and future sign-in screen.</p>
              <div className="product-logo">
                {logo ? (
                  <img src={logo} alt="Configured LingaaSys360 logo" />
                ) : (
                  <span>LingaaSys360</span>
                )}
              </div>
              <label>
                Logo image (PNG, JPEG, or WEBP · max 5 MB)
                <input
                  type="file"
                  accept="image/png,image/jpeg,image/webp"
                  onChange={(event) => upload(event.target.files?.[0])}
                />
              </label>
              {logoError && (
                <p role="alert" className="ops-error">
                  {logoError}
                </p>
              )}
              <button type="button" onClick={() => void removeLogo()}>
                Restore default branding
              </button>
            </div>
          )}
          {section === 'security' && (
            <div className="product-form">
              <h2>Two-Factor Authentication</h2>
              <p>
                Status:{' '}
                <strong>
                  {security.factorState === 'Enabled'
                    ? 'Enabled'
                    : 'Not configured'}
                </strong>
              </p>
              <div
                className="product-choice"
                role="group"
                aria-label="Authenticator App"
              >
                <strong>Authenticator App</strong>
                <span>
                  Use Google Authenticator, Microsoft Authenticator, 1Password,
                  Bitwarden, or another compatible TOTP app.
                </span>
                <span>
                  Status:{' '}
                  <strong>
                    {security.factorState === 'Enabled'
                      ? 'Enabled'
                      : security.factorState === 'Verification required'
                        ? 'Verification pending'
                        : security.factorState === 'Setup incomplete'
                          ? 'Setup incomplete'
                          : 'Not configured'}
                  </strong>
                </span>
                {security.factorState !== 'Enabled' &&
                  security.factorState !== 'Verification required' && (
                    <button
                      type="button"
                      className="ops-primary"
                      disabled={securityBusy}
                      onClick={() => void startAuthenticatorSetup()}
                    >
                      {security.factorState === 'Setup incomplete'
                        ? 'Restart Setup'
                        : 'Enable Authenticator App'}
                    </button>
                  )}
              </div>
              {security.factorState === 'Enabled' && (
                <div className="product-callout">
                  <h3>Authenticator App</h3>
                  {!disableTotpRequested ? (
                    <>
                      <p>
                        Sign-in now requires a valid authenticator code before
                        an application session is created.
                      </p>
                      <button
                        type="button"
                        className="ops-danger"
                        disabled={securityBusy}
                        onClick={() => {
                          setDisableTotpRequested(true);
                          setDisableTotpCode('');
                        }}
                      >
                        Disable Authenticator App
                      </button>
                    </>
                  ) : (
                    <>
                      <h3>Disable Authenticator App</h3>
                      <p>
                        Enter the current six-digit code from your authenticator
                        app to confirm.
                      </p>
                      <label>
                        Current code
                        <input
                          inputMode="numeric"
                          maxLength={6}
                          value={disableTotpCode}
                          onChange={(event) =>
                            setDisableTotpCode(
                              event.target.value.replace(/\D/g, ''),
                            )
                          }
                        />
                      </label>
                      <div className="ops-actions">
                        <button
                          type="button"
                          disabled={securityBusy}
                          onClick={() => {
                            setDisableTotpRequested(false);
                            setDisableTotpCode('');
                          }}
                        >
                          Cancel
                        </button>
                        <button
                          type="button"
                          className="ops-danger"
                          disabled={securityBusy}
                          onClick={() => void disableAuthenticatorApp()}
                        >
                          Verify and Disable
                        </button>
                      </div>
                    </>
                  )}
                </div>
              )}
              {security.factorState === 'Setup incomplete' && (
                <div className="product-callout">
                  <h3>Authenticator App Setup Incomplete</h3>
                  <p>
                    Setup was started earlier, but the QR code is no longer
                    available in this browser session. Restart setup to generate
                    a new QR code.
                  </p>
                  <button
                    type="button"
                    className="ops-primary"
                    disabled={securityBusy}
                    onClick={() => void startAuthenticatorSetup()}
                  >
                    Restart Setup
                  </button>
                </div>
              )}
              {security.factorState === 'Verification required' && totpQr && (
                <div className="product-callout">
                  <h3>Authenticator App Setup</h3>
                  <p>
                    Scan this QR code with your authenticator app, then enter
                    the current six-digit code. TOTP becomes enabled only after
                    backend verification succeeds.
                  </p>
                  {totpQr && (
                    <img
                      className="totp-qr"
                      src={totpQr}
                      alt="Authenticator setup QR code"
                    />
                  )}
                  <label>
                    6-digit code
                    <input
                      inputMode="numeric"
                      maxLength={6}
                      value={security.factorCode}
                      onChange={(event) =>
                        setSecurity({
                          ...security,
                          factorCode: event.target.value.replace(/\D/g, ''),
                        })
                      }
                    />
                  </label>
                  <div className="ops-actions">
                    <button
                      type="button"
                      disabled={securityBusy}
                      onClick={() => void cancelAuthenticatorSetup()}
                    >
                      Cancel Setup
                    </button>
                    <button
                      type="button"
                      className="ops-primary"
                      disabled={securityBusy}
                      onClick={() => void verifyAuthenticatorSetup()}
                    >
                      Verify and Enable
                    </button>
                  </div>
                </div>
              )}
              {recoveryCodes.length > 0 && (
                <div className="product-callout">
                  <h3>Recovery codes</h3>
                  <p>
                    Store these one-time recovery codes now. They are shown only
                    after verification.
                  </p>
                  <div className="recovery-code-grid">
                    {recoveryCodes.map((code) => (
                      <code key={code}>{code}</code>
                    ))}
                  </div>
                </div>
              )}
              {can('security_settings:view') && (
                <>
                  <h2>Session Timeout</h2>
                  <label>
                    Inactivity timeout
                    <select
                      value={security.timeout}
                      onChange={(event) =>
                        setSecurity({
                          ...security,
                          timeout: event.target.value,
                        })
                      }
                    >
                      <option value="15">15 minutes (default)</option>
                      <option value="30">30 minutes</option>
                      <option value="60">60 minutes</option>
                      <option value="custom">Custom</option>
                    </select>
                  </label>
                  {security.timeout === 'custom' && (
                    <label>
                      Custom minutes
                      <input
                        type="number"
                        min="1"
                        max="240"
                        value={security.customTimeout}
                        onChange={(event) =>
                          setSecurity({
                            ...security,
                            customTimeout: event.target.value,
                          })
                        }
                      />
                    </label>
                  )}
                  <label>
                    Password expiration policy
                    <select
                      value={security.passwordExpiry}
                      onChange={(event) =>
                        setSecurity({
                          ...security,
                          passwordExpiry: event.target.value,
                        })
                      }
                    >
                      <option value="30">30 days</option>
                      <option value="60">60 days</option>
                      <option value="90">90 days (default)</option>
                      <option value="180">180 days</option>
                      <option value="365">365 days</option>
                    </select>
                  </label>
                  <button
                    type="button"
                    className="ops-primary"
                    onClick={() => {
                      if (
                        !/^\d+$/.test(timeout) ||
                        +timeout < 1 ||
                        +timeout > 240
                      )
                        notify(
                          'Enter a timeout from 1 to 240 minutes.',
                          'error',
                        );
                      else
                        void api
                          .saveSecuritySettings(
                            Number(timeout),
                            Number(security.passwordExpiry),
                          )
                          .then(() =>
                            notify(
                              'Session timeout saved and enforced server-side.',
                            ),
                          )
                          .catch((error) =>
                            notify(apiErrorMessage(error), 'error'),
                          );
                    }}
                  >
                    Save Security Settings
                  </button>
                  <p className="ops-hint">
                    The timeout is enforced on authenticated server sessions.
                    Sign Out invalidates the current session immediately.
                  </p>
                </>
              )}
            </div>
          )}
          {section === 'privacy' && canSee('privacy') && (
            <div className="product-form">
              <h2>Monitoring & Privacy</h2>
              <p>
                Monitoring must be authorized, disclosed, role-restricted, and
                auditable.
              </p>
              {(
                [
                  ['monitoring', 'Monitoring enabled'],
                  ['screenshots', 'Screenshot policy'],
                  ['domainMonitoring', 'Domain monitoring policy'],
                  ['usbMonitoring', 'USB monitoring policy'],
                ] as const
              ).map(([key, label]) => (
                <label className="ops-check" key={key}>
                  <input
                    type="checkbox"
                    checked={privacy[key]}
                    onChange={(event) =>
                      setPrivacy({ ...privacy, [key]: event.target.checked })
                    }
                  />
                  {label}
                </label>
              ))}
              <label>
                Retention period (days)
                <input
                  type="number"
                  min="1"
                  max="3650"
                  value={privacy.retention}
                  onChange={(event) =>
                    setPrivacy({ ...privacy, retention: event.target.value })
                  }
                />
              </label>
              <button
                className="ops-primary"
                type="button"
                onClick={() => {
                  if (
                    !/^\d+$/.test(privacy.retention) ||
                    +privacy.retention < 1 ||
                    +privacy.retention > 3650
                  )
                    notify(
                      'Enter a retention period from 1 to 3650 days.',
                      'error',
                    );
                  else
                    void api
                      .savePrivacy({
                        monitoring_enabled: privacy.monitoring,
                        screenshots_enabled: privacy.screenshots,
                        domains_enabled: privacy.domainMonitoring,
                        usb_enabled: privacy.usbMonitoring,
                        retention_days: Number(privacy.retention),
                      })
                      .then(() =>
                        notify(
                          'Monitoring and privacy settings saved to the server.',
                        ),
                      )
                      .catch((error) =>
                        notify(apiErrorMessage(error), 'error'),
                      );
                }}
              >
                Save Privacy Settings
              </button>
              <p className="ops-hint">
                Screenshot and Live View access must be logged by the future
                backend. No hidden monitoring controls are provided.
              </p>
              <a href="#/audit-logs">Open Audit Logs →</a>
            </div>
          )}
          {section === 'agent' && canSee('agent') && (
            <div className="product-form settings-capability">
              <div className="settings-section-head">
                <div>
                  <p className="ops-kicker">AVAILABLE NOW</p>
                  <h2>Agent Configuration</h2>
                </div>
                <a
                  className="ops-primary auth-link-button"
                  href="#/agent-management"
                >
                  Open Agent Management
                </a>
              </div>
              <p>
                Enrollment tokens, published installers, and endpoint status are
                managed from Agent Management. Settings keeps this relationship
                visible without duplicating those controls.
              </p>
              <div className="settings-capability-grid">
                <article className="settings-capability-card">
                  <span className="ops-status">Managed surface</span>
                  <h3>Enrollment & Distribution</h3>
                  <p>
                    Use Agent Management to create enrollment tokens and review
                    published Windows artifacts.
                  </p>
                </article>
                <article className="settings-capability-card">
                  <span className="ops-status">
                    Available when agents connect
                  </span>
                  <h3>Endpoint Health</h3>
                  <p>
                    Connected device and agent status appears in Devices,
                    Dashboard, and Agent Management.
                  </p>
                </article>
                <article className="settings-capability-card settings-capability-card--muted">
                  <span className="ops-status">Not yet available</span>
                  <h3>Runtime Monitoring Policies</h3>
                  <p>
                    Collection controls will appear only after the authorized
                    agent collection model is implemented and tested.
                  </p>
                </article>
              </div>
            </div>
          )}
          {section === 'notifications' && canSee('notifications') && (
            <div className="product-form settings-capability">
              <div className="settings-section-head">
                <div>
                  <p className="ops-kicker">SERVER MANAGED</p>
                  <h2>Notifications</h2>
                </div>
                <a
                  className="ops-primary auth-link-button"
                  href="#/settings?section=security"
                >
                  Review Security Settings
                </a>
              </div>
              <p>
                Email delivery is controlled by the backend configuration. This
                page shows safe capability status only and never renders SMTP
                credentials or secret values.
              </p>
              <div className="settings-capability-grid">
                <article className="settings-capability-card">
                  <span className="ops-status">
                    {emailConfig?.source === 'server'
                      ? 'Server managed'
                      : 'Database managed'}
                  </span>
                  <h3>Email Notifications</h3>
                  <p>
                    {emailConfig?.configured
                      ? 'An email transport is configured for backend delivery.'
                      : 'No active email transport is available yet.'}
                  </p>
                </article>
                <article className="settings-capability-card">
                  <span className="ops-status">
                    {emailConfig?.is_enabled ? 'Enabled' : 'Unavailable'}
                  </span>
                  <h3>Authentication Email</h3>
                  <p>
                    {emailConfig?.is_enabled
                      ? 'Email OTP can use the configured backend mail service when a verified official email is available.'
                      : 'Email OTP is unavailable until mail delivery is configured, tested, and enabled.'}
                  </p>
                </article>
                <article className="settings-capability-card">
                  <span className="ops-status">
                    {emailConfig?.test_status
                      ? emailConfig.test_status.replace('_', ' ')
                      : 'Not loaded'}
                  </span>
                  <h3>Delivery Test</h3>
                  <p>
                    {emailConfig?.last_tested_at
                      ? `Last tested ${new Date(emailConfig.last_tested_at).toLocaleString()}.`
                      : 'A successful backend delivery test is required before enabling mail-dependent sign-in flows.'}
                  </p>
                </article>
              </div>
            </div>
          )}
          {section === 'retention' && canSee('retention') && (
            <div className="product-form settings-capability">
              <div className="settings-section-head">
                <div>
                  <p className="ops-kicker">AVAILABLE NOW</p>
                  <h2>Data & Retention</h2>
                </div>
                <a
                  className="ops-primary auth-link-button"
                  href="#/settings?section=privacy"
                >
                  Open Monitoring & Privacy
                </a>
              </div>
              <p>
                Current retention support is part of Monitoring & Privacy. This
                summary avoids duplicating the same editable setting in two
                places.
              </p>
              <div className="settings-capability-grid">
                <article className="settings-capability-card">
                  <span className="ops-status">Available now</span>
                  <h3>Monitoring Retention</h3>
                  <p>
                    Configured in Monitoring & Privacy as the current retention
                    period for supported monitoring records.
                  </p>
                </article>
                <article className="settings-capability-card settings-capability-card--muted">
                  <span className="ops-status">Not yet available</span>
                  <h3>Legal Holds</h3>
                  <p>
                    Legal hold and lifecycle automation are intentionally not
                    simulated in this portal.
                  </p>
                </article>
                <article className="settings-capability-card settings-capability-card--muted">
                  <span className="ops-status">Not yet available</span>
                  <h3>Export Lifecycle</h3>
                  <p>
                    Report export retention and scheduled deletion controls
                    require future backend support.
                  </p>
                </article>
              </div>
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
