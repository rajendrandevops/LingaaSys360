import QRCode from 'qrcode';
import { useEffect, useState, type FormEvent, type Ref } from 'react';
import {
  api,
  apiErrorMessage,
  assetUrl,
  type AdminUser,
} from '../lib/api/client';
import { useToast } from './Toast';
import './operations.css';
type Section = 'organization' | 'branding' | 'security' | 'privacy';
const sections: { id: Section; label: string }[] = [
  { id: 'organization', label: 'Organization' },
  { id: 'branding', label: 'Branding' },
  { id: 'security', label: 'Security' },
  { id: 'privacy', label: 'Monitoring & Privacy' },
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
  const canSee = (item: Section) =>
    item === 'security' ||
    (item === 'branding'
      ? Boolean(currentUser?.is_super_admin)
      : can('organization_settings:view'));
  const [organization, setOrganization] = useState({
    name: '',
    contactEmail: '',
    timezone: 'Asia/Kolkata',
  });
  const [security, setSecurity] = useState({
    timeout: '30',
    customTimeout: '45',
    passwordExpiry: '90',
    allowEmailOtp: true,
    factorState: 'Not configured' as
      'Not configured' | 'Setup required' | 'Verification required' | 'Enabled',
    factorMethod: '' as '' | 'Authenticator App' | 'Email OTP',
    factorCode: '',
  });
  const [securityBusy, setSecurityBusy] = useState(false);
  const [totpQr, setTotpQr] = useState('');
  const [smtpReady, setSmtpReady] = useState(false);
  const [recoveryCodes, setRecoveryCodes] = useState<string[]>([]);
  const [emailOtp, setEmailOtp] = useState({
    status: 'not_configured' as
      | 'enabled'
      | 'verification_required'
      | 'not_configured'
      | 'no_email'
      | 'unavailable',
    destination: null as string | null,
    verifiedAt: null as string | null,
    pendingToken: '',
    code: '',
    cooldownSeconds: 0,
  });
  const [email, setEmail] = useState({
    source: 'database' as 'server' | 'database',
    host: '',
    port: '587',
    mode: 'STARTTLS',
    sender: '',
    senderName: '',
    authenticationConfigured: false,
    password: '',
    to: '',
    cc: '',
    enabled: false,
    testStatus: 'not_tested',
    passwordConfigured: false,
  });
  const [privacy, setPrivacy] = useState({
    monitoring: false,
    screenshots: false,
    domainMonitoring: false,
    usbMonitoring: false,
    retention: '90',
  });
  const [logoError, setLogoError] = useState('');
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
    if (section === 'security' && can('notification_settings:view')) {
      api
        .emailConfiguration()
        .then((saved) => {
          if (!current) return;
          const nextEmail = {
            source: saved.source,
            host: saved.host,
            port: String(saved.port),
            mode: saved.security_mode.toUpperCase(),
            sender: saved.sender_address,
            senderName: saved.sender_display_name,
            authenticationConfigured: saved.authentication_configured,
            password: '',
            to: saved.test_recipient ?? '',
            cc: '',
            enabled: saved.is_enabled,
            testStatus: saved.test_status,
            passwordConfigured: saved.password_configured,
          };
          setEmail(nextEmail);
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
    if (status === 'verification_required') return 'Verification required';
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
            allowEmailOtp: saved.allow_email_otp,
          }));
        })
        .catch((error) => {
          if (current) notify(apiErrorMessage(error), 'error');
        });
    api
      .twoFactorMethods()
      .then((methods) => {
        if (current) {
          setSmtpReady(methods.email);
          setEmailOtp((value) => ({
            ...value,
            destination: methods.email_destination,
            status: methods.email_verified ? value.status : value.status,
          }));
        }
      })
      .catch(() => setSmtpReady(false));
    api
      .emailOtpStatus()
      .then((status) => {
        if (!current) return;
        setEmailOtp((value) => ({
          ...value,
          status: status.status,
          destination: status.destination,
          verifiedAt: status.email_verified_at,
          cooldownSeconds: status.cooldown_seconds,
        }));
      })
      .catch(() => undefined);
    api
      .totpStatus()
      .then((status) => {
        if (!current) return;
        setSecurity((value) => ({
          ...value,
          factorState:
            currentUser?.two_factor_method === 'email'
              ? 'Enabled'
              : totpStatusLabel(status.status),
          factorMethod:
            currentUser?.two_factor_method === 'email'
              ? 'Email OTP'
              : status.status === 'not_configured'
                ? value.factorMethod
                : 'Authenticator App',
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

  async function startEmailOtpSetup() {
    setSecurityBusy(true);
    try {
      const result = await api.startEmailOtp();
      setEmailOtp((value) => ({
        ...value,
        status: result.status,
        destination: result.destination,
        pendingToken: result.pending_token,
        cooldownSeconds: result.cooldown_seconds,
        code: '',
      }));
      setSecurity((value) => ({
        ...value,
        factorState: 'Verification required',
        factorMethod: 'Email OTP',
        factorCode: '',
      }));
      notify('Verification code sent to your official email address.');
    } catch (error) {
      notify(apiErrorMessage(error), 'error');
    } finally {
      setSecurityBusy(false);
    }
  }

  async function verifyEmailOtpSetup() {
    if (!emailOtp.pendingToken || !/^\d{6}$/.test(emailOtp.code)) {
      notify('Enter the six-digit code sent to your official email.', 'error');
      return;
    }
    setSecurityBusy(true);
    try {
      const result = await api.verifyEmailOtp(
        emailOtp.pendingToken,
        emailOtp.code,
      );
      setEmailOtp((value) => ({
        ...value,
        status: 'enabled',
        destination: result.destination,
        verifiedAt: new Date().toISOString(),
        pendingToken: '',
        code: '',
        cooldownSeconds: 0,
      }));
      setSecurity((value) => ({
        ...value,
        factorState: 'Enabled',
        factorMethod: 'Email OTP',
        factorCode: '',
      }));
      notify('Email OTP verified and enabled for future sign-ins.');
    } catch (error) {
      notify(apiErrorMessage(error), 'error');
    } finally {
      setSecurityBusy(false);
    }
  }

  async function resendEmailOtpSetup() {
    if (!emailOtp.pendingToken) return;
    setSecurityBusy(true);
    try {
      const result = await api.resendEmailOtp(emailOtp.pendingToken);
      setEmailOtp((value) => ({
        ...value,
        cooldownSeconds: result.cooldown_seconds,
        code: '',
      }));
      notify('A new verification code was sent.');
    } catch (error) {
      notify(apiErrorMessage(error), 'error');
    } finally {
      setSecurityBusy(false);
    }
  }

  async function testEmail() {
    if (!email.to.trim()) {
      notify('Enter a test recipient email address.', 'error');
      return;
    }
    try {
      const result = await api.testEmailConfiguration(email.to.trim() || null);
      const nextEmail = {
        source: result.source,
        host: result.host,
        port: String(result.port),
        mode: result.security_mode.toUpperCase(),
        sender: result.sender_address,
        senderName: result.sender_display_name,
        authenticationConfigured: result.authentication_configured,
        password: '',
        to: result.test_recipient ?? email.to.trim(),
        cc: '',
        enabled: result.is_enabled,
        testStatus: result.test_status,
        passwordConfigured: result.password_configured,
      };
      setEmail(nextEmail);
      notify(
        result.test_status === 'passed'
          ? 'Test email delivered successfully.'
          : 'Email test did not pass.',
        result.test_status === 'passed' ? 'success' : 'error',
      );
    } catch (error) {
      notify(apiErrorMessage(error), 'error');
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
                Status: <strong>{security.factorState}</strong>
              </p>
              <div className="ops-grid">
                <button
                  type="button"
                  className="product-choice"
                  disabled={securityBusy}
                  onClick={() => {
                    setSecurity({
                      ...security,
                      factorState: 'Setup required',
                      factorMethod: 'Authenticator App',
                      factorCode: '',
                    });
                    void startAuthenticatorSetup();
                  }}
                >
                  <strong>Authenticator App</strong>
                  <span>Server-issued TOTP secret with scannable QR setup</span>
                </button>
                <button
                  type="button"
                  className="product-choice"
                  disabled={
                    securityBusy || !smtpReady || emailOtp.status === 'no_email'
                  }
                  onClick={() => void startEmailOtpSetup()}
                >
                  <strong>Email OTP</strong>
                  <span>
                    {emailOtp.status === 'enabled'
                      ? `Verified destination ${emailOtp.destination ?? ''}`
                      : smtpReady
                        ? 'Verify your official email before enabling Email OTP'
                        : 'Available after the server mail service is configured'}
                  </span>
                </button>
              </div>
              {security.factorMethod === 'Authenticator App' &&
                security.factorState === 'Verification required' && (
                  <div className="product-callout">
                    <h3>Authenticator App setup</h3>
                    <p>
                      Scan this QR code with Google Authenticator, Microsoft
                      Authenticator, 1Password, Bitwarden, or another TOTP app.
                      Then enter the current six-digit code.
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
                    <button
                      type="button"
                      className="ops-primary"
                      disabled={securityBusy}
                      onClick={() => void verifyAuthenticatorSetup()}
                    >
                      Verify and Enable
                    </button>
                  </div>
                )}
              {security.factorMethod === 'Email OTP' &&
                security.factorState === 'Verification required' && (
                  <div className="product-callout">
                    <h3>Email OTP verification</h3>
                    <p>
                      Enter the six-digit code sent to{' '}
                      <strong>
                        {emailOtp.destination ?? 'your official email'}
                      </strong>
                      . The code is generated by the backend, expires shortly,
                      and is stored only as a digest.
                    </p>
                    <label>
                      6-digit code
                      <input
                        inputMode="numeric"
                        maxLength={6}
                        value={emailOtp.code}
                        onChange={(event) =>
                          setEmailOtp({
                            ...emailOtp,
                            code: event.target.value.replace(/\D/g, ''),
                          })
                        }
                      />
                    </label>
                    <div className="ops-actions">
                      <button
                        type="button"
                        className="ops-primary"
                        disabled={securityBusy}
                        onClick={() => void verifyEmailOtpSetup()}
                      >
                        Verify and Enable
                      </button>
                      <button
                        type="button"
                        disabled={securityBusy || emailOtp.cooldownSeconds > 0}
                        onClick={() => void resendEmailOtpSetup()}
                      >
                        {emailOtp.cooldownSeconds > 0
                          ? `Resend in ${emailOtp.cooldownSeconds}s`
                          : 'Resend Code'}
                      </button>
                    </div>
                  </div>
                )}
              {security.factorState === 'Enabled' && (
                <div className="product-callout">
                  <h3>
                    {security.factorMethod || 'Two-factor authentication'}{' '}
                    enabled
                  </h3>
                  <p>
                    Sign-in now requires the selected server-verified second
                    factor before an application session is created.
                  </p>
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
              <p>
                Enrollment states: Not configured → Verification required →
                Enabled after backend verification.
              </p>
              {can('security_settings:view') && (
                <>
                  <h2>Mail Service</h2>
                  {can('notification_settings:view') ? (
                    <>
                      <div className="ops-facts">
                        {[
                          [
                            'Status',
                            email.enabled ? 'Configured' : 'Unavailable',
                          ],
                          [
                            'Configuration',
                            email.source === 'server'
                              ? 'Server managed'
                              : 'Database fallback',
                          ],
                          ['Security', email.mode],
                          [
                            'Authentication',
                            email.authenticationConfigured
                              ? 'Configured'
                              : 'Not configured',
                          ],
                          [
                            'Password',
                            email.passwordConfigured
                              ? 'Stored outside this UI'
                              : 'Not configured',
                          ],
                          ['Test status', email.testStatus.replace('_', ' ')],
                        ].map(([label, value]) => (
                          <div key={label}>
                            <span>{label}</span>
                            <strong>{value}</strong>
                          </div>
                        ))}
                      </div>
                      <label>
                        Test recipient
                        <input
                          type="email"
                          value={email.to}
                          onChange={(event) =>
                            setEmail({ ...email, to: event.target.value })
                          }
                          placeholder="administrator@example.com"
                        />
                      </label>
                      <button
                        type="button"
                        disabled={!can('notification_settings:configure')}
                        onClick={() => void testEmail()}
                      >
                        Send Test Email
                      </button>
                      <p className="ops-hint">
                        SMTP infrastructure settings are managed by the backend
                        environment. Secrets are never returned to this console.
                      </p>
                    </>
                  ) : (
                    <p className="ops-hint">
                      Mail-service status is restricted to authorized
                      administrators.
                    </p>
                  )}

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
                      <option value="15">15 minutes</option>
                      <option value="30">30 minutes (default)</option>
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
                  <label className="ops-check">
                    <input
                      type="checkbox"
                      checked={security.allowEmailOtp}
                      onChange={(event) =>
                        setSecurity({
                          ...security,
                          allowEmailOtp: event.target.checked,
                        })
                      }
                    />
                    Allow Email OTP enrollment when the mail service is
                    available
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
                            security.allowEmailOtp,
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
        </section>
      </div>
    </div>
  );
}
