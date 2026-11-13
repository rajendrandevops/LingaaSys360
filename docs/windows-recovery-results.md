# Windows local recovery verification — October 14, 2026

The local application is operational on Windows 11. PostgreSQL 18.6 is running
on `127.0.0.1:5432`. The application connects as `lingaasys360_app`, not the
`postgres` administrator, to database `lingaasys360`. The database was verified
empty before the explicitly approved nine-migration upgrade. Its current and
repository head are both `9a4e2c7d1b60`. Dedicated-role privilege checks passed.

## Verified running URLs

- Web/login: <http://127.0.0.1:5173/#/login>
- API health: <http://127.0.0.1:8000/api/v1/health>
- OpenAPI: <http://127.0.0.1:8000/docs>
- Devices: <http://127.0.0.1:5173/#/devices> after authorized login.

The final web and health requests returned HTTP 200. The React entry module was
served successfully. Credentialed CORS permits the actual Vite origin. The
Windows launcher passed its read-only migration gate before starting both servers.

## Changes and validation

- Fresh Windows Python 3.12.10 environment; API and agent installed from their
  manifests. Node 24.20.0/npm 11.19.0 installed; `npm ci` preserved the lockfile.
- Corrected an identity-comparison bug: PostgreSQL `inet::text` retains `/32`.
  Using `host(inet_server_addr())` preserves exact host validation. Redacted,
  condition-specific diagnostics and regression tests were added.
- Explicit UTF-8 source-file reading fixed five Windows backend-test failures.
- Prettier preserves checkout line endings; generated Python caches and local
  recovery artifacts are excluded from formatting.
- `npm run dev:windows` now uses the Python launcher, keeping the Windows
  PowerShell execution policy unchanged. The earlier PowerShell file is retained.

| Executed verification                                            | Result                                |
| ---------------------------------------------------------------- | ------------------------------------- |
| Backend SQLite/domain/security suite                             | 259 passed, 7 deprecation warnings    |
| Windows PostgreSQL read-only integration                         | 39 passed, 1 pytest cache ACL warning |
| Windows agent suite                                              | 74 passed                             |
| Offline script/diagnostic regressions                            | 41 passed                             |
| Frontend TypeScript, ESLint, formatting, all 12 UI test files    | Passed individually                   |
| Frontend production build                                        | Passed                                |
| Python lint and dependency consistency                           | Passed                                |
| Real HTTP bootstrap, MFA, session timeout and logout             | Passed                                |
| Headless installed-Chrome login/MFA, Devices, refresh and logout | Passed                                |
| Native DPAPI enrollment, inventory, heartbeat and CLI            | Passed                                |
| Unreachable loopback transport followed by live reconnection     | Passed                                |

No pytest tests were skipped in the executed suites. The original Linux-only
PostgreSQL migration-rehearsal/concurrency suite was **not executed**: it requires
its private Unix-socket cluster, Linux ownership guards and executable paths.
The Windows suite uses server-enforced read-only transactions against the migrated
development database and does not claim equivalent concurrency/rehearsal coverage.
The combined `npm run check` encountered cross-sandbox pytest-cache access;
all its component checks passed in the appropriate execution context.

## Authorized administrator and device

One uniquely named recovery-test administrator was created through the normal
bootstrap API under explicit authorization. MFA was enrolled through normal
authenticated endpoints. Subsequent password-only login required the MFA
challenge, pending tokens could not authorize access, and MFA issued a normal
HttpOnly/SameSite cookie. Session metadata and expiry bounds were validated.
The normal session-timeout endpoint invalidated cookie and bearer access, and
normal logout also invalidated access. The full natural idle deadline was not
waited out; neither the clock nor the timeout policy was changed.

Credentials, TOTP secret and recovery codes are retained only in
`.local-recovery/admin.json`, restricted to the current Windows account, SYSTEM
and Administrators. The directory is Git-ignored. No passwords, MFA secrets,
session tokens or enrollment tokens were printed. Do not upload this directory.
The account remains until its removal is explicitly approved.

One Windows device was enrolled using an administrator-issued one-time token.
The token was not persisted. Its credential is DPAPI protected in the restricted
`.local-recovery/agent/` directory. Heartbeats populated real OS/address inventory,
last contact and online status. API and browser both confirmed the same device
in Devices. The reconnect check used an unavailable loopback endpoint, then the
real API; this is not a physical network-disconnect test. The device ID stayed
stable. A foreground agent is running; no service, installer or startup persistence
was installed. Diagnostic messages are in `.local-recovery/agent-diagnostics.log`.

## Repeat commands

Stop this recovery run's foreground servers deliberately before starting another
launcher; do not terminate arbitrary processes occupying its ports.

```powershell
npm.cmd run dev:windows
.\.venv\Scripts\python.exe -m lingaasys_agent --state-dir .local-recovery/agent run
```

Use `scripts/verify_windows_live.py` only for the retained authorized recovery
account/device. It reuses its protected credential file and refuses a duplicate
bootstrap when the existing account cannot be identified. It exercises session
timeout/logout and MFA replay protection. `scripts/verify_windows_browser.py`
requires the optional `playwright` package and installed Chrome; no browser
download is required. It saves no screenshots or traces. Browser installation
of Playwright was limited to this repository's virtual environment.

## Remaining limitations

- Natural idle expiration needs a full elapsed-time observation; isolated backend
  tests cover expiry semantics and real HTTP verified the timeout flow.
- Installer/MSI, service account ACLs, reboot recovery, service DPAPI sharing,
  physical disconnect/VPN transitions and uninstall require the dedicated Windows VM
  checklist. Foreground development success is not production readiness.
- npm audit reported 10 high-severity dependency advisories. The lockfile was
  preserved; package upgrades remain a separate reviewed task.
- Attendance, endpoint activity/app/URL collection, screenshots, USB, Live View,
  monitoring alerts and monitoring reports remain unavailable as documented.
  Empty monitoring screens do not establish implemented collection.
- The health response's `monitoring_agent: not_implemented` is a static legacy
  capability label; actual enrolled-device/heartbeat behavior was verified through
  the device API and browser. It does not advertise monitoring collection.

No production resources, existing credentials or PostgreSQL authentication
settings were changed. No Git commit or push was performed.
