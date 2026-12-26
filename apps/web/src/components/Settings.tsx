import { Icon } from './ui';
import QRCode from 'qrcode';
import PasskeySecurity from './PasskeySecurity';
import EmailTransportForm from './EmailTransportForm';
import OrganizationLogoForm from './OrganizationLogoForm';
import { useEffect, useRef, useState, type FormEvent, type Ref } from 'react';
import {
  api,
  apiErrorMessage,
  type AdminUser,
  type EmailConfiguration,
  type OrganizationProfile,
} from '../lib/api/client';
import {
  canPerform,
  timeoutSelection,
  validSessionTimeout,
  SESSION_TIMEOUT_MINUTES,
} from '../lib/settings';
import Skeleton from './Skeleton';
import { formatIstTimestamp } from '../lib/date-time';
import { useToast } from './Toast';
import './operations.css';
type Section =
  | 'organization'
  | 'security'
  | 'privacy'
  | 'agent'
  | 'notifications'
  | 'retention';
const sections: { id: Section; label: string }[] = [
  { id: 'organization', label: 'Organization' },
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
function SettingsSection({
  section,
  headingRef,
  currentUser,
  onOrganizationNameChange,
  onOrganizationLogoSaved,
  theme,
  onThemeChange,
  onSessionsRevoked,
}: {
  section: Section;
  headingRef: Ref<HTMLHeadingElement>;
  currentUser: AdminUser | null;
  onOrganizationNameChange: (name: string) => void;
  onOrganizationLogoSaved?: (profile: OrganizationProfile) => void;
  theme: 'light' | 'dark';
  onThemeChange: (theme: 'light' | 'dark') => void;
  onSessionsRevoked: (codes: string[]) => void;
}) {
  const can = (permission: string) => canPerform(currentUser, permission);
  const canSee = (item: Section) => {
    if (item === 'security') return true;
    if (item === 'notifications') return can('notification_settings:view');
    if (item === 'agent') return can('agents:view');
    return can('organization_settings:view');
  };
  const [organization, setOrganization] = useState({
    name: '',
    contactEmail: '',
    timezone: 'Asia/Kolkata',
  });
  const savedOrganization = useRef(organization);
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
  const mandatoryMfa = Boolean(
    currentUser?.is_super_admin || currentUser?.two_factor_required,
  );
  const passkeyActive = currentUser?.two_factor_method === 'webauthn';
  const [securityBusy, setSecurityBusy] = useState(false);
  const [totpActive, setTotpActive] = useState(false);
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
  const [emailConfig, setEmailConfig] = useState<EmailConfiguration | null>(
    null,
  );
  const notify = useToast();
  const [loadState, setLoadState] = useState<'loading' | 'ready' | 'error'>(
    'loading',
  );
  const [loadError, setLoadError] = useState('');
  const [loadAttempt, setLoadAttempt] = useState(0);
  const [saveBusy, setSaveBusy] = useState(false);
  const [saveState, setSaveState] = useState<{
    status: 'idle' | 'pending' | 'error' | 'success';
    message: string;
  }>({ status: 'idle', message: '' });
  const mutationInFlight = useRef(false);
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);
  function message(text: string, tone: 'success' | 'error' = 'success') {
    if (!mounted.current) return;
    setSaveState({ status: tone, message: text });
    notify(text, tone);
  }
  function beginSave() {
    if (mutationInFlight.current || loadState !== 'ready') return false;
    mutationInFlight.current = true;
    setSaveBusy(true);
    setSaveState({ status: 'pending', message: 'Saving changes…' });
    return true;
  }
  function endSave() {
    mutationInFlight.current = false;
    if (mounted.current) setSaveBusy(false);
  }
  const [logoProfile, setLogoProfile] = useState<OrganizationProfile | null>(
    null,
  );
  const viewOrganization = can('organization_settings:view');
  const viewSecurity = can('security_settings:view');
  const viewNotifications = can('notification_settings:view');
  const viewAgent = can('agents:view');
  useEffect(() => {
    let current = true;
    async function load() {
      try {
        if (section === 'organization' && viewOrganization) {
          const profile = await api.organization();
          if (!current) return;
          setLogoProfile(profile);
          savedOrganization.current = {
            name: profile.name,
            contactEmail: profile.contact_email ?? '',
            timezone: profile.timezone,
          };
          setOrganization(savedOrganization.current);
        }
        if (
          (section === 'privacy' || section === 'retention') &&
          viewOrganization
        ) {
          const saved = await api.privacy();
          if (!current) return;
          setPrivacy({
            monitoring: Boolean(saved.monitoring_enabled),
            screenshots: Boolean(saved.screenshots_enabled),
            domainMonitoring: Boolean(saved.domains_enabled),
            usbMonitoring: Boolean(saved.usb_enabled),
            retention: String(saved.retention_days ?? 90),
          });
        }
        if (section === 'notifications' && viewNotifications) {
          const saved = await api.emailConfiguration();
          if (!current) return;
          setEmailConfig(saved);
        }
        if (section === 'security') {
          const [saved, status] = await Promise.all([
            viewSecurity ? api.securitySettings() : Promise.resolve(null),
            api.totpStatus(),
          ]);
          if (!current) return;
          setTotpActive(status.status === 'enabled');
          setSecurity((value) => ({
            ...value,
            ...(saved
              ? {
                  ...timeoutSelection(saved.session_timeout_minutes),
                  passwordExpiry: String(saved.password_expiry_days),
                }
              : {}),
            factorState: totpStatusLabel(status.status),
            factorMethod:
              status.status === 'not_configured' ? '' : 'Authenticator App',
            factorCode: '',
          }));
        }
        if (current) setLoadState('ready');
      } catch (error) {
        if (current) {
          setLoadError(apiErrorMessage(error));
          setLoadState('error');
        }
      }
    }
    void load();
    return () => {
      current = false;
    };
  }, [
    section,
    viewOrganization,
    viewSecurity,
    viewNotifications,
    viewAgent,
    loadAttempt,
  ]);
  async function saveOrganization(event: FormEvent) {
    event.preventDefault();
    if (!can('organization_settings:configure')) return;
    if (
      organization.name.trim().length < 2 ||
      (organization.contactEmail &&
        !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(organization.contactEmail))
    ) {
      message(
        'Enter an organization name and a valid optional email.',
        'error',
      );
      return;
    }
    if (!beginSave()) return;
    try {
      const saved = await api.saveOrganization({
        name: organization.name.trim(),
        contact_email: organization.contactEmail.trim() || null,
        timezone: organization.timezone,
      });
      savedOrganization.current = {
        name: saved.name,
        contactEmail: saved.contact_email ?? '',
        timezone: saved.timezone,
      };
      setOrganization(savedOrganization.current);
      onOrganizationNameChange(saved.name);
      message('Organization settings saved to the server.');
    } catch (error) {
      message(apiErrorMessage(error), 'error');
    } finally {
      endSave();
    }
  }
  function totpStatusLabel(
    status: 'not_configured' | 'verification_required' | 'enabled',
  ) {
    if (status === 'enabled') return 'Enabled';
    if (status === 'verification_required') return 'Setup incomplete';
    return 'Not configured';
  }

  async function startAuthenticatorSetup() {
    if (!currentUser || !beginSave()) return;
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
      message(
        'Authenticator QR code generated. Scan it, then enter the six-digit code.',
      );
    } catch (error) {
      message(apiErrorMessage(error), 'error');
    } finally {
      setSecurityBusy(false);
      endSave();
    }
  }

  async function cancelAuthenticatorSetup() {
    if (!currentUser || !beginSave()) return;
    setSecurityBusy(true);
    try {
      const result = await api.cancelTotp();
      setTotpActive(result.status === 'enabled');
      setTotpQr('');
      setRecoveryCodes([]);
      setSecurity((value) => ({
        ...value,
        factorState: totpStatusLabel(result.status),
        factorMethod: result.status === 'enabled' ? 'Authenticator App' : '',
        factorCode: '',
      }));
      message('Authenticator setup canceled.');
    } catch (error) {
      message(apiErrorMessage(error), 'error');
    } finally {
      setSecurityBusy(false);
      endSave();
    }
  }

  async function verifyAuthenticatorSetup() {
    if (!/^\d{6}$/.test(security.factorCode)) {
      message('Enter the six-digit code from your authenticator app.', 'error');
      return;
    }
    if (!currentUser || !beginSave()) return;
    setSecurityBusy(true);
    try {
      const result = await api.verifyTotp(security.factorCode);
      setTotpActive(true);
      setRecoveryCodes(result.recovery_codes);
      setSecurity((value) => ({
        ...value,
        factorState: 'Enabled',
        factorMethod: 'Authenticator App',
        factorCode: '',
      }));
      setTotpQr('');
      message('Authenticator app setup verified. Save the recovery codes now.');
    } catch (error) {
      message(apiErrorMessage(error), 'error');
    } finally {
      setSecurityBusy(false);
      endSave();
    }
  }

  async function disableAuthenticatorApp() {
    if (!/^\d{6}$/.test(disableTotpCode)) {
      message('Enter the current six-digit authenticator code.', 'error');
      return;
    }
    if (!currentUser || !beginSave()) return;
    setSecurityBusy(true);
    try {
      await api.disableTotp(disableTotpCode);
      setTotpActive(false);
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
      message(
        'Authenticator App disabled. You can enable a new second factor from Security settings when ready.',
      );
    } catch (error) {
      message(apiErrorMessage(error), 'error');
    } finally {
      setSecurityBusy(false);
      endSave();
    }
  }

  const timeout =
    security.timeout === 'custom' ? security.customTimeout : security.timeout;
  async function saveSecurity() {
    if (!can('security_settings:configure')) return;
    if (!validSessionTimeout(timeout)) {
      message('Enter a timeout from 5 to 1440 minutes.', 'error');
      return;
    }
    if (!beginSave()) return;
    try {
      const saved = await api.saveSecuritySettings(
        Number(timeout),
        Number(security.passwordExpiry),
      );
      setSecurity((value) => ({
        ...value,
        ...timeoutSelection(saved.session_timeout_minutes),
        passwordExpiry: String(saved.password_expiry_days),
      }));
      message(
        'Security settings saved. The server enforces the session timeout.',
      );
    } catch (error) {
      message(apiErrorMessage(error), 'error');
    } finally {
      endSave();
    }
  }
  async function savePrivacy() {
    if (!can('organization_settings:configure')) return;
    if (
      !/^\d+$/.test(privacy.retention) ||
      +privacy.retention < 1 ||
      +privacy.retention > 3650
    ) {
      message('Enter a retention period from 1 to 3650 days.', 'error');
      return;
    }
    if (!beginSave()) return;
    try {
      const saved = await api.savePrivacy({
        monitoring_enabled: privacy.monitoring,
        screenshots_enabled: privacy.screenshots,
        domains_enabled: privacy.domainMonitoring,
        usb_enabled: privacy.usbMonitoring,
        retention_days: Number(privacy.retention),
      });
      setPrivacy({
        monitoring: Boolean(saved.monitoring_enabled),
        screenshots: Boolean(saved.screenshots_enabled),
        domainMonitoring: Boolean(saved.domains_enabled),
        usbMonitoring: Boolean(saved.usb_enabled),
        retention: String(saved.retention_days),
      });
      message(
        'Privacy configuration saved. Collection and automatic deletion are not implemented.',
      );
    } catch (error) {
      message(apiErrorMessage(error), 'error');
    } finally {
      endSave();
    }
  }
  const canEditSection =
    section === 'organization' || section === 'privacy'
      ? can('organization_settings:configure')
      : true;
  return (
    <div className="ops settings-workspace">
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
          {canSee(section) && loadState === 'loading' && (
            <div role="status" aria-busy="true">
              <p>Loading saved settings…</p>
              <Skeleton lines={4} />
            </div>
          )}
          {canSee(section) && loadState === 'error' && (
            <div>
              <p role="alert">Settings could not be loaded. {loadError}</p>
              <button
                className="ops-primary"
                type="button"
                onClick={() => {
                  setLoadState('loading');
                  setLoadError('');
                  setLoadAttempt((value) => value + 1);
                }}
              >
                Retry settings
              </button>
            </div>
          )}
          {saveState.status !== 'idle' && (
            <p
              className={`settings-feedback settings-feedback--${saveState.status}`}
              role={saveState.status === 'error' ? 'alert' : 'status'}
            >
              {saveState.message}
            </p>
          )}
          {canSee(section) && loadState === 'ready' && (
            <>
              {!canEditSection && (
                <p className="ops-hint">
                  You have view-only access to this configuration.
                </p>
              )}
              <fieldset
                className="settings-fields"
                disabled={saveBusy || securityBusy || !canEditSection}
                aria-busy={saveBusy}
                onChange={() => {
                  if (!mutationInFlight.current)
                    setSaveState({ status: 'idle', message: '' });
                }}
              >
                <legend className="sr-only">Settings controls</legend>
                {section === 'organization' && canSee('organization') && (
                  <form className="product-form" onSubmit={saveOrganization}>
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
                        aria-label="Timezone"
                        value={organization.timezone}
                        onChange={(event) =>
                          setOrganization({
                            ...organization,
                            timezone: event.target.value,
                          })
                        }
                      >
                        {[
                          ...new Set([
                            'Asia/Kolkata',
                            'UTC',
                            'America/Los_Angeles',
                            'America/New_York',
                            'Europe/London',
                            organization.timezone,
                          ]),
                        ].map((timezone) => (
                          <option key={timezone}>{timezone}</option>
                        ))}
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
                    <button
                      className="ops-primary"
                      disabled={!can('organization_settings:configure')}
                    >
                      Save Settings
                    </button>
                    <button
                      type="button"
                      disabled={!can('organization_settings:configure')}
                      onClick={() => {
                        setOrganization(savedOrganization.current);
                        setSaveState({ status: 'idle', message: '' });
                      }}
                    >
                      Cancel organization edits
                    </button>
                  </form>
                )}
                {section === 'organization' && canSee('organization') && (
                  <OrganizationLogoForm
                    profile={logoProfile}
                    canUpload={Boolean(
                      currentUser?.is_super_admin &&
                      can('organization_settings:configure'),
                    )}
                    onSaved={(profile) => {
                      setLogoProfile(profile);
                      onOrganizationLogoSaved?.(profile);
                    }}
                  />
                )}
                {section === 'security' && (
                  <div className="product-form security-workspace">
                    <div className="security-overview">
                      <div>
                        <h2>Two-Factor Authentication</h2>
                        <p>
                          Protect your account with a verified second factor.
                        </p>
                      </div>
                      <p className="security-status">
                        Status:{' '}
                        <strong>
                          {passkeyActive || totpActive
                            ? 'Enabled'
                            : security.factorState}
                        </strong>
                        {mandatoryMfa &&
                          (currentUser?.is_super_admin
                            ? ' - Required for Super Admin'
                            : ' - Required by account policy')}
                      </p>
                    </div>
                    <p className="mfa-policy-note">
                      {mandatoryMfa
                        ? 'Direct disabling is restricted by policy. At least one verified authentication method must remain active. Replace your authenticator or switch to an available method.'
                        : 'Manage your selected verification method and recovery options.'}
                    </p>
                    <div className="authentication-methods">
                      {!passkeyActive && (
                        <div
                          className="product-choice mfa-method"
                          role="group"
                          aria-label="Authenticator App"
                        >
                          <span className="method-symbol" aria-hidden="true">
                            <Icon name="devices" />
                          </span>
                          {totpActive && (
                            <span className="endpoint-badge endpoint-badge--online method-state">
                              Active
                            </span>
                          )}
                          <h3>
                            {totpActive
                              ? 'Current method: Authenticator App'
                              : 'Authenticator App'}
                          </h3>
                          <p>
                            Use a rotating verification code from a compatible
                            authenticator.
                          </p>
                          {currentUser?.two_factor_method !== 'webauthn' &&
                            security.factorState === 'Not configured' && (
                              <button
                                type="button"
                                className="ops-primary"
                                disabled={securityBusy}
                                onClick={() => void startAuthenticatorSetup()}
                              >
                                Enable Authenticator App
                              </button>
                            )}
                          {security.factorState === 'Enabled' && (
                            <div className="mfa-method-actions">
                              <button
                                type="button"
                                className="ops-primary"
                                disabled={securityBusy}
                                onClick={() => void startAuthenticatorSetup()}
                              >
                                Replace authenticator
                              </button>
                              <p>
                                Sign in with MFA within the last five minutes
                                before replacing your authenticator. Your
                                current method stays active until the
                                replacement is verified.
                              </p>
                              {!disableTotpRequested ? (
                                <>
                                  {!mandatoryMfa && (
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
                                  )}
                                </>
                              ) : (
                                <>
                                  <h3>Disable Authenticator App</h3>
                                  <p>
                                    Enter the current six-digit code from your
                                    authenticator app to confirm.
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
                                      onClick={() =>
                                        void disableAuthenticatorApp()
                                      }
                                    >
                                      Verify and Disable
                                    </button>
                                  </div>
                                </>
                              )}
                            </div>
                          )}
                        </div>
                      )}
                      {!totpQr &&
                        security.factorState !== 'Verification required' && (
                          <PasskeySecurity
                            onSessionsRevoked={onSessionsRevoked}
                            method={
                              passkeyActive
                                ? 'webauthn'
                                : security.factorState === 'Enabled'
                                  ? 'totp'
                                  : null
                            }
                          />
                        )}
                    </div>
                    <p className="ops-hint security-recovery-note">
                      Recovery codes appear only after successful verification.
                      Store them privately. A successful method switch retires
                      the previous method and revokes previous recovery codes
                      and sessions.
                    </p>
                    <details
                      className="method-switching"
                      aria-label="How switching works"
                    >
                      <summary>How switching works</summary>
                      <ol>
                        <li>
                          <strong>Verify your identity</strong>
                          <span>
                            Confirm your current method with recent MFA.
                          </span>
                        </li>
                        <li>
                          <strong>Register the new method</strong>
                          <span>
                            Set up and verify the replacement authenticator or
                            security key.
                          </span>
                        </li>
                        <li>
                          <strong>Confirm switch</strong>
                          <span>
                            Only one primary MFA method is active at a time. The
                            previous method stays active until the replacement
                            is verified, then is retired. Previous recovery
                            codes and sessions are revoked after a successful
                            switch.
                          </span>
                        </li>
                      </ol>
                    </details>
                    {security.factorState === 'Setup incomplete' && (
                      <div className="product-callout">
                        <h3>Authenticator App Setup Incomplete</h3>
                        <p>
                          Setup was started earlier, but the QR code is no
                          longer available in this browser session. Restart
                          setup to generate a new QR code.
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
                    {security.factorState === 'Verification required' &&
                      totpQr && (
                        <div className="product-callout totp-setup">
                          <h3>Authenticator App Setup</h3>
                          {totpActive && (
                            <p role="status">
                              Replacement in progress. Your current
                              authenticator remains active; canceling keeps it
                              unchanged.
                            </p>
                          )}
                          <p>
                            Scan this QR code with your authenticator app, then
                            enter the current six-digit code. TOTP becomes
                            enabled only after backend verification succeeds.
                            This is a TOTP setup QR, separate from any browser
                            passkey phone-pairing prompt.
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
                                  factorCode: event.target.value.replace(
                                    /\D/g,
                                    '',
                                  ),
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
                          Store these one-time recovery codes now. They are
                          shown only after verification.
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
                        <fieldset
                          className="settings-fields product-form security-session-fields"
                          disabled={!can('security_settings:configure')}
                        >
                          <legend className="sr-only">
                            Session and password policy
                          </legend>
                          <h2>Session and password policy</h2>
                          <p>
                            The Windows-local absolute lifetime is a separate
                            operator-managed opt-in. This form changes the
                            existing idle timeout only; it does not activate or
                            extend an absolute deadline.
                          </p>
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
                                min={SESSION_TIMEOUT_MINUTES.min}
                                max={SESSION_TIMEOUT_MINUTES.max}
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
                            disabled={!can('security_settings:configure')}
                            onClick={() => void saveSecurity()}
                          >
                            Save Security Settings
                          </button>
                          <p className="ops-hint">
                            The timeout is enforced on authenticated server
                            sessions. Sign Out invalidates the current session
                            immediately.
                          </p>
                        </fieldset>
                        {!can('security_settings:configure') && (
                          <p className="ops-hint">
                            You have view-only access to global security
                            settings.
                          </p>
                        )}
                      </>
                    )}
                  </div>
                )}
                {section === 'privacy' && canSee('privacy') && (
                  <div className="product-form">
                    <h2>Monitoring & Privacy</h2>
                    <p>
                      Saved policy configuration only. These switches do not
                      start monitoring. Collection, runtime enforcement, and
                      automatic deletion are not implemented.
                    </p>
                    {(
                      [
                        ['monitoring', 'Monitoring policy requested'],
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
                            setPrivacy({
                              ...privacy,
                              [key]: event.target.checked,
                            })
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
                          setPrivacy({
                            ...privacy,
                            retention: event.target.value,
                          })
                        }
                      />
                    </label>
                    <button
                      className="ops-primary"
                      type="button"
                      onClick={() => void savePrivacy()}
                    >
                      Save Privacy Settings
                    </button>
                    <p className="ops-hint">
                      Monitoring must be authorized and disclosed. Future
                      screenshot and Live View access require backend access
                      auditing before release.
                    </p>
                    {can('audit_logs:view') && (
                      <a className="nav-action" href="#/audit-logs">
                        Open Audit Logs →
                      </a>
                    )}
                  </div>
                )}
                {section === 'agent' && canSee('agent') && (
                  <div className="product-form settings-capability">
                    <div className="settings-section-head">
                      <div>
                        <p className="ops-kicker">AVAILABLE NOW</p>
                        <h2>Agent Configuration</h2>
                      </div>
                      <a className="nav-action" href="#/agent-management">
                        Open Agent Management
                      </a>
                    </div>
                    <p>
                      Enrollment authorization requires agent configuration
                      permission. Downloads are available only after a real
                      Windows artifact is published. Device connectivity comes
                      from heartbeat records; monitoring collection is not
                      implemented.
                    </p>
                    <dl className="settings-status-list">
                      <div>
                        <dt>Device assignment & security</dt>
                        <dd>
                          Managed in the contextual Device Details drawer.
                          Heartbeat status reflects the last received report.
                        </dd>
                      </div>
                      <div>
                        <dt>Runtime monitoring</dt>
                        <dd>
                          Unavailable. Saving a policy does not start endpoint
                          collection.
                        </dd>
                      </div>
                    </dl>
                  </div>
                )}
                {section === 'notifications' && canSee('notifications') && (
                  <div className="product-form settings-capability">
                    <div className="settings-section-head">
                      <div>
                        <p className="ops-kicker">EMAIL CONFIGURATION</p>
                        <h2>Notifications</h2>
                      </div>
                    </div>
                    <p>
                      Configure transport below. Stored secrets are never
                      displayed. Email OTP and automatic alert delivery are not
                      available in this release.
                    </p>
                    <dl className="settings-status-list">
                      <div>
                        <dt>Configuration source</dt>
                        <dd>
                          {emailConfig
                            ? emailConfig.source === 'server'
                              ? 'Server managed'
                              : 'Database managed'
                            : 'Not loaded'}
                        </dd>
                      </div>
                      <div>
                        <dt>Email transport</dt>
                        <dd>
                          {emailConfig?.configured
                            ? 'Configured; this does not enable alert delivery or email sign-in.'
                            : 'No active email transport available.'}
                        </dd>
                      </div>
                      <div>
                        <dt>Delivery test</dt>
                        <dd>
                          {emailConfig?.test_status?.replaceAll('_', ' ') ??
                            'Not loaded'}
                          {emailConfig?.last_tested_at
                            ? ` ? ${formatIstTimestamp(emailConfig.last_tested_at)}`
                            : '. No persisted delivery test timestamp. Environment-managed test results are not persisted.'}
                        </dd>
                      </div>
                    </dl>
                  </div>
                )}
                {section === 'notifications' && canSee('notifications') && (
                  <EmailTransportForm
                    config={emailConfig}
                    canConfigure={can('notification_settings:configure')}
                    onSaved={() => setLoadAttempt((value) => value + 1)}
                  />
                )}
                {section === 'retention' && canSee('retention') && (
                  <div className="product-form settings-capability">
                    <div className="settings-section-head">
                      <div>
                        <p className="ops-kicker">CONFIGURATION ONLY</p>
                        <h2>Data & Retention</h2>
                      </div>
                      <a
                        className="nav-action"
                        href="#/settings?section=privacy"
                      >
                        Open Monitoring & Privacy
                      </a>
                    </div>
                    <p>
                      Current retention support is part of Monitoring & Privacy.
                      The saved period is a policy value; automatic deletion is
                      not implemented.
                    </p>
                    <dl className="settings-status-list">
                      <div>
                        <dt>Saved retention policy</dt>
                        <dd>
                          {privacy.retention} days. Saving this value does not
                          delete records.
                        </dd>
                      </div>
                    </dl>
                    <details className="settings-limitations">
                      <summary>Unavailable lifecycle controls</summary>
                      <p>
                        Legal holds, automatic deletion and scheduled
                        report-export cleanup require future backend support.
                      </p>
                    </details>
                  </div>
                )}
              </fieldset>
            </>
          )}
        </section>
      </div>
    </div>
  );
}

type SettingsProps = Omit<Parameters<typeof SettingsSection>[0], 'section'>;
export default function Settings(props: SettingsProps) {
  const [section, setSection] = useState<Section>(requestedSection);
  useEffect(() => {
    const onHash = () => setSection(requestedSection());
    window.addEventListener('hashchange', onHash);
    return () => window.removeEventListener('hashchange', onHash);
  }, []);
  return <SettingsSection key={section} section={section} {...props} />;
}
