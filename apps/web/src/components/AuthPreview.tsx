import QRCode from 'qrcode';
import { useEffect, useState, type FormEvent, type KeyboardEvent } from 'react';
import {
  api,
  apiErrorMessage,
  pendingAuthentication,
  type AuthResult,
  type TotpStart,
} from '../lib/api/client';
import { BrandMark } from './ui';
import './auth-preview.css';

type Screen = 'login' | 'verify';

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
}: {
  screen: Screen;
  logo: string | null;
  organizationName?: string;
}) {
  const [bootstrapRequired, setBootstrapRequired] = useState<boolean | null>(
    null,
  );
  const [username, setUsername] = useState('');
  const [displayName, setDisplayName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [code, setCode] = useState('');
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
        if (current) setBootstrapRequired(result.bootstrap_required);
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
        if (current) setError(apiErrorMessage(requestError));
      })
      .finally(() => {
        if (current) setBusy(false);
      });
    return () => {
      current = false;
    };
  }, [pending.state, screen, totpSetup]);

  function routeResult(result: AuthResult) {
    if (result.authentication_state === 'authenticated') {
      if (result.recovery_codes?.length) {
        setRecoveryCodes(result.recovery_codes);
        return;
      }
      window.location.hash = '#/dashboard';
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
      setError(apiErrorMessage(requestError));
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
      routeResult(result);
    } catch (requestError) {
      setPassword('');
      setError(apiErrorMessage(requestError));
    } finally {
      setBusy(false);
    }
  }

  async function verify(event: FormEvent) {
    event.preventDefault();
    if (!/^\d{6}$/.test(code)) {
      setError('Enter the current six-digit verification code.');
      return;
    }
    setBusy(true);
    setError('');
    try {
      const result =
        pending.state === 'two_factor_enrollment_required'
          ? await api.verifyChallengeTotp(code)
          : await api.verifyChallenge(code);
      routeResult(result);
    } catch (requestError) {
      setError(apiErrorMessage(requestError));
    } finally {
      setBusy(false);
    }
  }

  async function changeRequiredPassword(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError('');
    try {
      const result = await api.pendingPasswordChange(password, confirmPassword);
      setPassword('');
      setConfirmPassword('');
      routeResult(result);
    } catch (requestError) {
      setError(apiErrorMessage(requestError));
    } finally {
      setBusy(false);
    }
  }

  const verificationExpired =
    screen === 'verify' && !pending.token && recoveryCodes.length === 0;
  return (
    <main className="auth-page">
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
          <div className="auth-story__badge">WORKFORCE OPERATIONS · INDIA</div>
          <h2>One secure view of your managed workplace.</h2>
          <p>
            Administration, policy, and monitoring controls designed around
            transparency, accountability, and authorized access.
          </p>
        </section>
        <section className="auth-card" aria-busy={busy}>
          <div className="auth-brand">
            {logo ? (
              <img src={logo} alt={`${organizationName} logo`} />
            ) : (
              <>
                <BrandMark />
                <strong>
                  LingaaSys<span>360</span>
                </strong>
              </>
            )}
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
                  setRecoveryCodes([]);
                  window.location.hash = '#/dashboard';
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
                      minLength={14}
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
                    minLength={14}
                    required
                  />
                </label>
                <small>
                  Use 14 or more characters. Long passphrases are supported.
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
                  ? 'Secure your account'
                  : 'Verify it’s you'}
              </h1>
              <p>
                {pending.method === 'email'
                  ? 'Enter the one-time code sent to your registered email address.'
                  : pending.state === 'two_factor_enrollment_required'
                    ? 'Scan the QR code with an authenticator app, then enter its current code.'
                    : 'Enter the current code from your authenticator app.'}
              </p>
              {totpQr && (
                <img
                  className="auth-qr"
                  src={totpQr}
                  alt="Authenticator enrollment QR code"
                />
              )}
              <form onSubmit={verify}>
                <label>
                  Six-digit code
                  <input
                    className="auth-code"
                    inputMode="numeric"
                    autoComplete="one-time-code"
                    maxLength={6}
                    value={code}
                    onChange={(event) =>
                      setCode(event.target.value.replace(/\D/g, ''))
                    }
                    autoFocus
                    required
                  />
                </label>
                {error && (
                  <p role="alert" className="auth-error">
                    {error}
                  </p>
                )}
                <button
                  className="ops-primary"
                  type="submit"
                  disabled={busy || !/^\d{6}$/.test(code)}
                >
                  {busy ? 'Verifying…' : 'Verify and continue'}
                </button>
                {pending.method === 'email' && (
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => {
                      setBusy(true);
                      setError('');
                      api
                        .resendChallenge()
                        .then(() => setNotice('A new code was sent.'))
                        .catch((requestError) =>
                          setError(apiErrorMessage(requestError)),
                        )
                        .finally(() => setBusy(false));
                    }}
                  >
                    Send a new code
                  </button>
                )}
              </form>
              {notice && (
                <p role="status" className="auth-success">
                  {notice}
                </p>
              )}
              <a href="#/login" onClick={() => setError('')}>
                Use another account
              </a>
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
                      minLength={14}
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
                    minLength={14}
                    required
                  />
                </label>
                <small>
                  Use at least 14 characters and avoid your username or email
                  name.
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
                  {busy ? 'Creating…' : 'Create Super Administrator'}
                </button>
              </form>
            </>
          ) : (
            <>
              <h1>Welcome back</h1>
              <p>Sign in to the {organizationName} administration console.</p>
              {notice && (
                <p role="status" className="auth-success">
                  {notice}
                </p>
              )}
              <form onSubmit={signIn}>
                <label>
                  Username or email
                  <input
                    autoComplete="username"
                    value={username}
                    onChange={(event) => setUsername(event.target.value)}
                    required
                    autoFocus
                  />
                </label>
                <label>
                  Password
                  <div className="auth-password">
                    <input
                      type={showPassword ? 'text' : 'password'}
                      autoComplete="off"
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
          <p className="auth-foot">
            Authorized access only. Administrative actions are audited.
          </p>
        </section>
      </div>
    </main>
  );
}
