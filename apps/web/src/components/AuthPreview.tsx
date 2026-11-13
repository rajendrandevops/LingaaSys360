import { browserCeremony } from '../lib/webauthn';
import QRCode from 'qrcode';
import { useEffect, useState, type FormEvent, type KeyboardEvent } from 'react';
import {
  api,
  apiErrorMessage,
  clearAccessToken,
  pendingAuthentication,
  type AdminUser,
  type AuthResult,
  type TotpStart,
} from '../lib/api/client';
import { validVerificationCode } from '../lib/authentication';
import { BrandLogo, Icon } from './ui';
import { clearReturnRoute, restoredRoute } from '../lib/routes';
import {
  passwordRequirements,
  type PasswordPolicy,
  passwordConfirmationError,
  passwordPolicyErrors,
} from '../lib/password-policy';
import './auth-preview.css';

type Screen = 'login' | 'verify';

export function authErrorMessage(error: unknown): string {
  if (
    error &&
    typeof error === 'object' &&
    'code' in error &&
    error.code === 'mfa_recovery_required'
  ) {
    return 'Unable to verify your account. Contact your IT administrator.';
  }
  return apiErrorMessage(error);
}

function EyeIcon({ hidden }: { hidden: boolean }) {
  return hidden ? (
    <svg viewBox="0 0 24 24" aria-hidden="true">
      <path d="M3 3l18 18M10.6 10.7a2 2 0 002.7 2.7M9.9 4.2A11.8 11.8 0 0112 4c5.5 0 9 5 9 5a18 18 0 01-3.1 3.6M6.2 6.2C4.2 7.5 3 9 3 9s3.5 5 9 5c.7 0 1.4-.1 2-.2" />
    </svg>
  ) : (
    <svg viewBox="0 0 24 24" aria-hidden="true">
      <path d="M3 12s3.5-5 9-5 9 5 9 5-3.5 5-9 5-9-5-9-5z" />
      <circle cx="12" cy="12" r="2.3" />
    </svg>
  );
}

export default function AuthPreview({
  screen,
  logo,
  organizationName = 'LingaaSys360',
  sessionMessage = '',
  canRestoreRoute,
}: {
  screen: Screen;
  logo: string | null;
  organizationName?: string;
  sessionMessage?: string;
  canRestoreRoute: (route: string, user: AdminUser) => boolean;
}) {
  const [bootstrapRequired, setBootstrapRequired] = useState<boolean | null>(
    null,
  );
  const [bootstrapPolicy, setBootstrapPolicy] = useState<PasswordPolicy>();
  const [username, setUsername] = useState('');
  const [displayName, setDisplayName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [code, setCode] = useState('');
  const [useRecoveryCode, setUseRecoveryCode] = useState(false);
  const [expired, setExpired] = useState(false);
  const [showPassword, setShowPassword] = useState(false);
  const [capsLock, setCapsLock] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [totpSetup, setTotpSetup] = useState<TotpStart | null>(null);
  const [totpQr, setTotpQr] = useState('');
  const [recoveryCodes, setRecoveryCodes] = useState<string[]>([]);
  const pending = pendingAuthentication();

  useEffect(() => {
    let current = true;
    api
      .bootstrapStatus()
      .then((result) => {
        if (current) {
          setBootstrapRequired(result.bootstrap_required);
          setBootstrapPolicy(result.password_policy);
        }
      })
      .catch(() => {
        if (current)
          setError(
            'The administration service is unavailable. Try again shortly.',
          );
      });
    return () => {
      current = false;
    };
  }, []);

  useEffect(() => {
    if (screen === 'login') {
      clearAccessToken();
      setTotpSetup(null);
      setTotpQr('');
      setRecoveryCodes([]);
      setCode('');
      setExpired(false);
      setUseRecoveryCode(false);
    }
    setShowPassword(false);
    setPassword('');
    setConfirmPassword('');
  }, [screen]);

  useEffect(() => {
    if (
      screen !== 'verify' ||
      pending.state !== 'two_factor_enrollment_required' ||
      totpSetup
    )
      return;
    let current = true;
    setBusy(true);
    api
      .startChallengeTotp()
      .then(async (setup) => {
        const qr = await QRCode.toDataURL(setup.otpauth_uri, {
          width: 224,
          margin: 2,
          color: { dark: '#102731', light: '#ffffff' },
        });
        if (current) {
          setTotpSetup(setup);
          setTotpQr(qr);
        }
      })
      .catch((requestError) => {
        if (current) setError(authErrorMessage(requestError));
      })
      .finally(() => {
        if (current) setBusy(false);
      });
    return () => {
      current = false;
    };
  }, [pending.state, screen, totpSetup]);

  useEffect(() => {
    if (screen !== 'verify' || !pending.expiresAt) return;
    const timer = window.setTimeout(
      () => {
        clearAccessToken();
        setTotpSetup(null);
        setTotpQr('');
        setCode('');
        setExpired(true);
      },
      Math.max(0, pending.expiresAt - Date.now()),
    );
    return () => window.clearTimeout(timer);
  }, [screen, pending.expiresAt]);

  async function restartSetup() {
    setBusy(true);
    setError('');
    setCode('');
    setTotpQr('');
    try {
      const setup = await api.startChallengeTotp(true);
      const qr = await QRCode.toDataURL(setup.otpauth_uri, {
        width: 224,
        margin: 2,
      });
      setTotpSetup(setup);
      setTotpQr(qr);
      setNotice(
        'Setup restarted. Discard the previous QR code and scan this one.',
      );
    } catch (requestError) {
      setTotpSetup(null);
      setError(authErrorMessage(requestError));
    } finally {
      setBusy(false);
    }
  }

  async function cancelSetup() {
    setBusy(true);
    try {
      await api.cancelChallengeTotp();
    } catch (requestError) {
      setError(authErrorMessage(requestError));
    } finally {
      clearAccessToken();
      setTotpSetup(null);
      setTotpQr('');
      setBusy(false);
      clearReturnRoute();
      window.location.hash = '#/login';
    }
  }

  async function finishSignIn() {
    if (pendingAuthentication().state === 'password_change_required') {
      setRecoveryCodes([]);
      return;
    }
    const profile = await api.me();
    window.location.hash = restoredRoute((route) =>
      canRestoreRoute(route, profile),
    );
  }

  async function routeResult(result: AuthResult) {
    setExpired(false);
    setTotpSetup(null);
    setTotpQr('');
    if (result.recovery_codes?.length) {
      setRecoveryCodes(result.recovery_codes);
      return;
    }
    if (result.authentication_state === 'authenticated') {
      await finishSignIn();
    } else {
      setCode('');
      window.location.hash = '#/verify';
    }
  }

  function updateCaps(event: KeyboardEvent<HTMLInputElement>) {
    setCapsLock(event.getModifierState('CapsLock'));
  }

  async function bootstrap(event: FormEvent) {
    event.preventDefault();
    const policyErrors = passwordPolicyErrors(password, {
      username,
      email,
      displayName,
      policy: bootstrapPolicy,
    });
    const confirmationError = passwordConfirmationError(
      password,
      confirmPassword,
    );
    if (policyErrors.length || confirmationError) {
      setError(
        [
          ...policyErrors,
          ...(confirmationError ? [confirmationError] : []),
        ].join(' '),
      );
      return;
    }
    setBusy(true);
    setError('');
    setNotice('');
    try {
      await api.bootstrap({
        username: username.trim(),
        display_name: displayName.trim(),
        email: email.trim() || null,
        password,
        confirm_password: confirmPassword,
      });
      setDisplayName('');
      setEmail('');
      setPassword('');
      setConfirmPassword('');
      setNotice(
        'Super Administrator created successfully. Sign in to continue.',
      );
      setBootstrapRequired(false);
    } catch (requestError) {
      setError(authErrorMessage(requestError));
    } finally {
      setBusy(false);
    }
  }

  async function signIn(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError('');
    setNotice('');
    try {
      const result = await api.login({ username: username.trim(), password });
      setPassword('');
      await routeResult(result);
    } catch (requestError) {
      setPassword('');
      setError(authErrorMessage(requestError));
    } finally {
      setBusy(false);
    }
  }

  async function verifyPasskey() {
    setBusy(true);
    setError('');
    try {
      const options = await api.passkeyLoginOptions();
      const credential = await browserCeremony(options, false);
      await routeResult(
        await api.passkeyLoginVerify(options.challenge_id, credential),
      );
    } catch (error) {
      setError(authErrorMessage(error));
    } finally {
      setBusy(false);
    }
  }

  async function verify(event: FormEvent) {
    event.preventDefault();
    if (!validVerificationCode(code, useRecoveryCode)) {
      setError(
        useRecoveryCode
          ? 'Enter a recovery code in XXXXXXXX-XXXXXXXX format.'
          : 'Enter the current six-digit verification code.',
      );
      return;
    }
    setBusy(true);
    setError('');
    try {
      const result =
        pending.state === 'two_factor_enrollment_required'
          ? await api.verifyChallengeTotp(code)
          : await api.verifyChallenge(code.trim().toUpperCase());
      await routeResult(result);
    } catch (requestError) {
      setError(authErrorMessage(requestError));
    } finally {
      setBusy(false);
    }
  }

  async function changeRequiredPassword(event: FormEvent) {
    event.preventDefault();
    const policyErrors = passwordPolicyErrors(password, {
      username: pending.user?.username ?? username,
      email: pending.user?.email ?? '',
      displayName: pending.user?.display_name,
      policy: pending.user?.password_policy,
    });
    const confirmationError = passwordConfirmationError(
      password,
      confirmPassword,
    );
    if (policyErrors.length || confirmationError) {
      setError(
        [
          ...policyErrors,
          ...(confirmationError ? [confirmationError] : []),
        ].join(' '),
      );
      return;
    }
    setBusy(true);
    setError('');
    try {
      const result = await api.pendingPasswordChange(password, confirmPassword);
      setPassword('');
      setConfirmPassword('');
      await routeResult(result);
    } catch (requestError) {
      setError(authErrorMessage(requestError));
    } finally {
      setBusy(false);
    }
  }

  const verificationExpired =
    screen === 'verify' &&
    (expired || !pending.token) &&
    recoveryCodes.length === 0;
  const visibleSessionMessage =
    sessionMessage === 'API connected' ||
    sessionMessage === 'Loading persisted records'
      ? ''
      : sessionMessage;
  return (
    <main
      className={`auth-page${screen === 'verify' && pending.state === 'two_factor_enrollment_required' ? ' auth-page--enrollment' : ''}`}
    >
      <div className="auth-building" aria-hidden="true">
        <img
          src="/brand/lingaasys360-reference.png"
          alt=""
          width={1672}
          height={941}
          decoding="async"
        />
      </div>
      <div className="auth-ambient" aria-hidden="true">
        <span />
        <span />
        <span />
      </div>
      <div className="auth-layout">
        <section
          className="auth-story"
          aria-label="LingaaSys360 administration"
        >
          <p className="auth-story__eyebrow">WORKPLACE INTELLIGENCE</p>
          <h2>One secure view of your managed workplace.</h2>
          <p className="auth-story__description">
            Bring your people, devices and operations together in one workspace.
          </p>
          <div className="auth-story__footer">
            <span aria-hidden="true" />
            Clarity. Confidence. Control.
          </div>
        </section>
        <section className="auth-card" aria-busy={busy}>
          <div className="auth-brand">
            <BrandLogo src={logo} organizationName={organizationName} />
          </div>
          <span className="auth-kicker">
            {bootstrapRequired
              ? 'SECURE INITIAL SETUP'
              : 'ADMINISTRATION PORTAL'}
          </span>
          {screen === 'verify' && recoveryCodes.length > 0 ? (
            <>
              <h1>Save your recovery codes</h1>
              <p>
                These one-time codes are shown only now. Store them securely
                before continuing.
              </p>
              <div className="auth-recovery">
                {recoveryCodes.map((item) => (
                  <code key={item}>{item}</code>
                ))}
              </div>
              <button
                className="ops-primary"
                type="button"
                onClick={() => {
                  void finishSignIn()
                    .then(() => setRecoveryCodes([]))
                    .catch((requestError) =>
                      setError(authErrorMessage(requestError)),
                    );
                }}
              >
                I have saved these codes
              </button>
            </>
          ) : verificationExpired ? (
            <>
              <h1>Verification expired</h1>
              <p>Return to sign in to start a new secure verification.</p>
              <a className="ops-primary auth-link-button" href="#/login">
                Return to sign in
              </a>
            </>
          ) : screen === 'verify' &&
            pending.state === 'password_change_required' ? (
            <>
              <h1>Create a new password</h1>
              <p>
                Your administrator requires a password change before access is
                granted.
              </p>
              <form onSubmit={changeRequiredPassword} noValidate>
                <label>
                  New password
                  <div className="auth-password">
                    <input
                      type={showPassword ? 'text' : 'password'}
                      autoComplete="new-password"
                      value={password}
                      onChange={(event) => {
                        setPassword(event.target.value);
                        setShowPassword(false);
                      }}
                      onKeyUp={updateCaps}
                      required
                    />
                    <button
                      type="button"
                      onClick={() => setShowPassword(!showPassword)}
                      aria-label={
                        showPassword ? 'Hide password' : 'Show password'
                      }
                    >
                      <EyeIcon hidden={showPassword} />
                    </button>
                  </div>
                </label>
                <label>
                  Confirm new password
                  <input
                    type="password"
                    autoComplete="new-password"
                    value={confirmPassword}
                    onChange={(event) => setConfirmPassword(event.target.value)}
                    onKeyUp={updateCaps}
                    required
                  />
                </label>
                <small>
                  {passwordRequirements(pending.user?.password_policy)}
                </small>
                {capsLock && (
                  <p className="auth-caps" role="status">
                    Caps Lock is on.
                  </p>
                )}
                {error && (
                  <p role="alert" className="auth-error">
                    {error}
                  </p>
                )}
                <button className="ops-primary" type="submit" disabled={busy}>
                  {busy ? 'Updating…' : 'Update password and continue'}
                </button>
              </form>
            </>
          ) : screen === 'verify' ? (
            <>
              <h1>
                {pending.state === 'two_factor_enrollment_required'
                  ? 'Set up your authenticator'
                  : 'Verify your identity'}
              </h1>
              <p id="auth-verification-description">
                {pending.state === 'two_factor_enrollment_required'
                  ? 'Scan this QR code with your authenticator app, then enter the six-digit code.'
                  : useRecoveryCode
                    ? 'Enter one of your saved recovery codes.'
                    : pending.method === 'webauthn'
                      ? 'Verify with your passkey or security key. Your browser may offer verification using a phone.'
                      : 'Enter the six-digit verification code from your authenticator app.'}
              </p>
              {totpQr && (
                <img
                  className="auth-qr"
                  src={totpQr}
                  alt="Authenticator enrollment QR code"
                />
              )}
              {pending.state === 'two_factor_enrollment_required' && (
                <div className="ops-actions">
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void restartSetup()}
                  >
                    Restart setup
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void cancelSetup()}
                  >
                    Cancel and sign out
                  </button>
                </div>
              )}
              {pending.method === 'webauthn' && !useRecoveryCode ? (
                <>
                  <button
                    className="ops-primary"
                    type="button"
                    disabled={busy}
                    onClick={() => void verifyPasskey()}
                  >
                    {busy ? 'Verifying?' : 'Verify with passkey'}
                  </button>
                  {error && (
                    <p className="auth-error" role="alert">
                      {error}
                    </p>
                  )}
                </>
              ) : (
                <form onSubmit={verify}>
                  <label>
                    {useRecoveryCode ? 'Recovery code' : 'Six-digit code'}
                    <input
                      className={`auth-code${useRecoveryCode ? ' auth-code--recovery' : ''}`}
                      aria-invalid={Boolean(error)}
                      aria-describedby={
                        error
                          ? 'auth-verification-description auth-verification-error'
                          : 'auth-verification-description'
                      }
                      inputMode={useRecoveryCode ? 'text' : 'numeric'}
                      autoComplete="one-time-code"
                      maxLength={useRecoveryCode ? 17 : 6}
                      value={code}
                      onChange={(event) =>
                        setCode(
                          useRecoveryCode
                            ? event.target.value.toUpperCase()
                            : event.target.value.replace(/\D/g, ''),
                        )
                      }
                      autoFocus
                      required
                    />
                  </label>
                  {error && (
                    <p
                      id="auth-verification-error"
                      role="alert"
                      className="auth-error"
                    >
                      {error}
                    </p>
                  )}
                  <button
                    className="ops-primary"
                    type="submit"
                    disabled={
                      busy ||
                      !validVerificationCode(code, useRecoveryCode) ||
                      (pending.state === 'two_factor_enrollment_required' &&
                        !totpQr)
                    }
                  >
                    {busy ? 'Verifying…' : 'Verify and continue'}
                  </button>
                </form>
              )}
              {pending.state === 'second_factor_required' && (
                <button
                  className="auth-secondary"
                  type="button"
                  disabled={busy}
                  aria-pressed={useRecoveryCode}
                  onClick={() => {
                    setUseRecoveryCode(!useRecoveryCode);
                    setCode('');
                    setError('');
                  }}
                >
                  {useRecoveryCode
                    ? pending.method === 'webauthn'
                      ? 'Use passkey'
                      : 'Use authenticator code'
                    : 'Use a recovery code'}
                </button>
              )}
              {notice && (
                <p role="status" className="auth-success">
                  {notice}
                </p>
              )}
              <a
                className="auth-switch"
                href="#/login"
                onClick={() => {
                  clearAccessToken();
                  clearReturnRoute();
                  setTotpSetup(null);
                  setTotpQr('');
                  setCode('');
                  setError('');
                }}
              >
                Sign in with another account
              </a>
              <p className="auth-assistance">
                Having trouble verifying? Contact your IT administrator.
              </p>
            </>
          ) : bootstrapRequired === null && !error ? (
            <>
              <h1>Checking workspace</h1>
              <p>Confirming the secure administration state…</p>
              <div className="auth-loader" aria-label="Loading" />
            </>
          ) : bootstrapRequired ? (
            <>
              <h1>Create Super Administrator</h1>
              <p>
                This one-time setup closes after the first account is created.
              </p>
              <form onSubmit={bootstrap} noValidate>
                <label>
                  Username
                  <input
                    autoComplete="username"
                    value={username}
                    onChange={(event) => setUsername(event.target.value)}
                    minLength={3}
                    required
                  />
                </label>
                <label>
                  Display name
                  <input
                    autoComplete="name"
                    value={displayName}
                    onChange={(event) => setDisplayName(event.target.value)}
                    minLength={2}
                    required
                  />
                </label>
                <label>
                  Email (optional)
                  <input
                    type="email"
                    autoComplete="email"
                    value={email}
                    onChange={(event) => setEmail(event.target.value)}
                  />
                </label>
                <label>
                  Password
                  <div className="auth-password">
                    <input
                      type={showPassword ? 'text' : 'password'}
                      autoComplete="new-password"
                      value={password}
                      onChange={(event) => {
                        setPassword(event.target.value);
                        setShowPassword(false);
                      }}
                      onKeyUp={updateCaps}
                      required
                    />
                    <button
                      type="button"
                      onClick={() => setShowPassword(!showPassword)}
                      aria-label={
                        showPassword ? 'Hide password' : 'Show password'
                      }
                    >
                      <EyeIcon hidden={showPassword} />
                    </button>
                  </div>
                </label>
                <label>
                  Confirm password
                  <input
                    type="password"
                    autoComplete="new-password"
                    value={confirmPassword}
                    onChange={(event) => setConfirmPassword(event.target.value)}
                    onKeyUp={updateCaps}
                    required
                  />
                </label>
                <small>{passwordRequirements(bootstrapPolicy)}</small>
                {capsLock && (
                  <p className="auth-caps" role="status">
                    Caps Lock is on.
                  </p>
                )}
                {error && (
                  <p role="alert" className="auth-error">
                    {error}
                  </p>
                )}
                <button className="ops-primary" type="submit" disabled={busy}>
                  {busy ? 'Creating…' : 'Create Super Administrator'}
                </button>
              </form>
            </>
          ) : (
            <>
              <h1 className="sr-only">Sign in to your account</h1>
              {notice && (
                <p role="status" className="auth-success">
                  {notice}
                </p>
              )}
              <form onSubmit={signIn}>
                <label>
                  Username or email
                  <div className="auth-field-icon">
                    <Icon name="user" size={19} />
                    <input
                      autoComplete="username"
                      value={username}
                      onChange={(event) => setUsername(event.target.value)}
                      required
                      autoFocus
                    />
                  </div>
                </label>
                <label>
                  Password
                  <div className="auth-password auth-field-icon">
                    <Icon name="lock" size={19} />
                    <input
                      type={showPassword ? 'text' : 'password'}
                      autoComplete="current-password"
                      value={password}
                      onChange={(event) => {
                        setPassword(event.target.value);
                        setShowPassword(false);
                      }}
                      onKeyUp={updateCaps}
                      required
                    />
                    <button
                      type="button"
                      onClick={() => setShowPassword(!showPassword)}
                      aria-label={
                        showPassword ? 'Hide password' : 'Show password'
                      }
                    >
                      <EyeIcon hidden={showPassword} />
                    </button>
                  </div>
                </label>
                {capsLock && (
                  <p className="auth-caps" role="status">
                    Caps Lock is on.
                  </p>
                )}
                {error && (
                  <p role="alert" className="auth-error">
                    {error}
                  </p>
                )}
                <button className="ops-primary" type="submit" disabled={busy}>
                  {busy ? 'Signing in…' : 'Sign in securely'}
                </button>
              </form>
            </>
          )}
          {visibleSessionMessage && (
            <p className="auth-success" role="status">
              {visibleSessionMessage}
            </p>
          )}
          <p className="auth-foot">
            Authorized access only. Administrative actions are audited.
          </p>
        </section>
      </div>
    </main>
  );
}
