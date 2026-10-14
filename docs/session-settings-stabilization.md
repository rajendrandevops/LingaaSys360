# Session and Settings stabilization — 10 October 2026

This change fixes the confirmed refresh logout, inactivity enforcement and Settings action contrast defects. It preserves the existing MFA policy, authorization dependencies and application design. No migrations, real account changes or primary database writes were performed for verification.

## Root causes and implementation

- The frontend kept the application token only in a module variable and redirected before attempting server authentication on reload. Completed browser authentication now sets an opaque **HttpOnly, SameSite=Strict session cookie** scoped to `/api/v1`. It uses the existing hashed session records; pending MFA tokens remain memory-only. The frontend sends credentials and restores the user through `/auth/me` before rendering protected content. No application token is stored in localStorage or sessionStorage.
- Every protected API request previously extended `last_activity_at` and `expires_at`, allowing polling to keep an idle user signed in. Requests now validate both stored expiry and the current configured timeout measured from last activity. Only the explicit `/auth/activity` endpoint renews the idle deadline. User gestures trigger it with a short throttle; polling and window focus do not.
- The frontend previously used the login response lifetime and restarted a full local timer on mount. `/auth/session` supplies the actual remaining lifetime and policy without renewing it. The browser controller rechecks the server at the deadline and periodically, including policy changes from other tabs. Backend expiry remains authoritative even when tabs are suspended or JavaScript is unavailable.
- Settings saves broadcast non-secret policy changes and renew the saving session against the newly saved policy. Reducing the timeout applies on the next authenticated request. Increasing it does not resurrect a session past its previously issued expiry; active sessions renew against the new policy on activity.
- `.ops-panel a` overrode primary action text. The generic selector now excludes `.ops-primary`, keeping Agent, Notifications and Retention links readable in the existing design.
- Authentication initialization service failures retain the requested route and provide Retry. Login restores a validated local return route. Logout clears operational caches, revokes the server session, deletes the cookie and broadcasts to other tabs. A non-secret per-tab sign-out marker prevents a failed network logout from silently restoring the cookie on reload.

## Browser security and configuration

Cookie-authenticated mutations require an exact configured Origin and `X-LingaaSys-Request: browser`. CORS permits credentials only for configured origins and permits that custom header. Native API clients retain Bearer support. Authentication responses have `Cache-Control: no-store`.

The default frontend API base is same-origin `/api/v1`; Vite proxies it to the local API. Production should serve frontend and API under the same HTTPS origin and proxy `/api/v1` to FastAPI. Set `LINGAASYS_ENVIRONMENT=production` (or another non-development/non-test value) so the cookie is Secure. An explicitly configured cross-site API base is incompatible with the Strict cookie; use same-origin deployment or genuinely same-site origins. Do not loosen SameSite for convenience.

Existing services were not restarted. Backend processes must load the changed code and Vite must load its proxy configuration before manual verification. Existing sessions created before this browser-cookie contract may require one fresh login. No schema change is required.

## Verification

Backend verification uses the existing isolated runner: dotenv is disabled before app/database imports; PostgreSQL and network connection functions are blocked; SQLAlchemy connections are restricted to in-memory SQLite. Browser verification uses fresh synthetic SQLite records, blocks PostgreSQL and backend dotenv loading, restricts Vite dotenv lookup to the private workspace, binds test services to allocated loopback ports and uses a separate Chrome profile. Only harness-owned processes are stopped. No real credentials or business records are exercised.

Regression coverage includes cookie restoration/privacy, CSRF rejection, cookie deletion, production Secure flag, MFA pending-token isolation, five-minute boundary expiry using a controlled clock, polling non-renewal, activity renewal, immediate shorter policy, non-revival after expiry, invalid Bearer handling, frontend gesture throttling, timer cleanup and cross-tab events.

Actual checks:

| Check                                                                        | Result               |
| ---------------------------------------------------------------------------- | -------------------- |
| Complete isolated Python suite (200 API, 19 startup, 57 agent)               | 276 PASS             |
| Targeted session regressions, including atomic policy save                   | 13 PASS, no warnings |
| Frontend contract/fake-clock tests                                           | 28 PASS              |
| TypeScript, ESLint, Prettier, frontend production build                      | PASS                 |
| Changed Python Ruff lint/format, syntax/import through tests, Git whitespace | PASS                 |
| Actual Chrome HTTP/UI assertions                                             | 55 PASS              |

Chrome verified the same-origin API proxy and refresh on Dashboard/Settings/Security, saved custom values 12→5, organization persistence, primary link contrast on all three reported sections, load/save/pending error recovery, delayed initialization and service failures, valid and malformed nested URLs, cookie privacy, trusted activity across two tabs, logout across tabs/reload/browser Back, dark-theme action contrast, return routes and rejection of expired sessions. Dashboard and Settings had no document overflow at 1440, 820 and 390 pixel widths. Zero uncaught exceptions and zero console.error calls were observed. Injected failures and authentication expiry deliberately produced failed requests; this is not a claim that the network log was entirely error-free.

The five-minute boundary and polling/gesture semantics use fake/controlled-clock tests. Browser expiry was verified by expiring only synthetic session records; no five-minute wall-clock wait or real session mutation was used. Keyboard/screen-reader accessibility compliance, Firefox and Windows agent acceptance are not established by these results.

Retained sanitized Chrome evidence: `apps/api/.venv-test/session-ui-upi2suf1/results.json` and ten synthetic screenshots. All test-owned processes were stopped. The repeatable harness is `scripts/verify_session_ui.py`; run it using the existing API runtime virtual environment. It creates a fresh private workspace, synthetic records and test-only encryption material; it never loads the application's `.env` or opens PostgreSQL connections.

Earlier checks exposed one obsolete source-string assertion for Bearer authentication; it was updated to assert the cookie contract and stale-response guard. Browser harness selector and screenshot-frame-size problems were corrected without relaxing application/security assertions. Final checks above passed.

## Remaining release limitations

The previously documented production blockers remain: department/object authorization, independent employee inventory and CRUD, real telemetry collection, Windows service/installer validation and production operations. This stabilization must not be described as completion of live monitoring or full production readiness. PostgreSQL concurrency checks for the existing MFA implementation are historical; new cookie/idle contracts are exercised on SQLite and actual HTTP/browser requests, not a newly approved PostgreSQL concurrency environment.

## Files changed in this stabilization

- Backend: `app/domains/auth/dependencies.py`, `router.py`, `service.py`, `app/domains/settings/router.py`, `app/main.py`.
- Frontend: `src/App.tsx`, `components/AuthPreview.tsx`, `components/operations.css`, `data/operational.ts`, `lib/api/client.ts`, `lib/routes.ts`, new `lib/session.ts`, `vite.config.ts`.
- Tests: `apps/api/tests/conftest.py`, `test_frontend_ui_contracts.py`, new `test_browser_sessions.py`; frontend `authentication.test.mjs`, `routes.test.mjs`, new `session.test.mjs`; new `scripts/verify_session_ui.py`; root `package.json` test command.
- Documentation: this report, `authentication-architecture.md`, `mandatory-mfa-rollout.md`, and a dated update in `production-readiness-review.md`.

Earlier uncommitted changes remain intact. The frontend production build regenerated ignored `apps/web/dist` artifacts. No dependencies were installed, services belonging to the user were stopped, migrations were executed, or Git changes pushed.
