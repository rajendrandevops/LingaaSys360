# Four-group implementation and verification results

Verified 2026-10-20 (America/Los_Angeles). Existing Phase 4E branding/design and
Phase 4F genuine PDF/CSV exports were preserved. Work stayed local; no commit,
push, Git reset/clean/restore, live migration, live record/credential change,
monitoring activation, absolute session-cap activation or agent installation/
start/deployment was performed.

## Completion status

| Batch | Delivered | Status |
| --- | --- | --- |
| 1 — Login branding | Removed left duplicate logo; original card logo with seamless compositing; building/navy composition, Sidebar and accessibility retained | Implemented and visually verified |
| 2 — Dashboard landing | Fresh/explicitly logged-out login defaults to Dashboard; bounded intentional restoration and authenticated refresh retained | Implemented and verified |
| 3 — Alternative MFA | Gated password-first WebAuthn backend, optional migration, native browser UI, verified method replacement/recovery, crypto/security/PG/browser tests | Implemented in isolation; live rollout **not activated**, physical phone verification pending |
| 4 — Endpoint/attendance | Existing agent/assignment audit, executable interval accounting and policy/authorization-intent validators, activation checklist | Safe foundation milestone implemented/tested; collection, uninstall transport, spool, signed updates and production deployment remain incomplete |
| 5 — Regression/evidence | Full suites, private PostgreSQL/Chrome, 20 routes at three widths, PDF/CSV and final screenshots | Passed; limitations below |

## Batch 1: faithful branding

`AuthPreview.tsx` no longer renders the hero's duplicate logo. The workplace
heading, building artwork, orange action, responsive composition and existing
Sidebar branding remain. `auth-preview.css` uses transparent card-logo wrapper
and card-only multiply compositing. The original flattened PNG was not rewritten,
recolored, cropped, replaced or approximated. A new transparent raster was **not**
created: the source includes a white matte and soft edges; the permitted seamless
presentation fallback preserves those pixels. It does not claim source alpha
transparency. The exact tagline remains CREATING SYSTEMS FOR HUMANITY.

17 Login/MFA/recovery/sidebar captures passed, plus two collapsed-symbol detail
images. Original-image dimensions, containment, accessible alternatives and
viewport fit were checked. Before/after assets remain available:

- Before: `apps/web/dist/branding-visuals/login-1366.png`
- After: `apps/web/dist/four-groups/branding/login-1366.png`
- Other after views: `login-1024.png`, `login-390.png`, `mfa-1366.png`,
  `mfa-1024.png`, `mfa-390.png`, `sidebar-expanded-1366.png`,
  `sidebar-collapsed-1366.png` in the same folder.
- Machine-readable evidence: `apps/web/dist/four-groups/branding/results.json`.

## Batch 2: route restoration root cause and correction

Previously `lingaasys-return-route` was consumed without provenance or age,
allowing an old Reports route to become a fresh login destination. Return intent
now records a matching route, `deep-link`/`expired` reason and timestamp. It is
single-use, expires after 15 minutes, rejects future/malformed metadata, and
passes the existing local-route and permission checks. An unmarked legacy route
is ignored. Explicit logout and account switching clear both keys. Authenticated
refresh does not consume or replace the current route.

Eight isolated Chrome groups verify fresh MFA -> Dashboard, Reports and Devices
logout/relogin, authenticated refresh, intentional Devices deep link, denied
unauthorized restoration, fresh expiry restoration and account switching. These
routing fixtures simulate API outcomes; cryptographic authentication is separately
verified by the backend/passkey/PG suites. Evidence:
`apps/web/dist/four-groups/routing/results.json` and `restored-reports.png`.

## Batch 3: standards-based alternate MFA

The user still supplies a password. The selected primary second factor is TOTP
or WebAuthn. Login uses the account-bound pending password challenge; native
`navigator.credentials.create/get` communicates with the platform authenticator.
Phone/hybrid QR is supplied by the browser when supported. No application-created
passkey QR or unverified confirmation endpoint exists.

Replacement requires a recent MFA-strength session and fresh proof from the
current factor (or an unused recovery code). The new factor verifies before the
old is revoked. Successful passkey enrollment revokes sessions, rotates one-time
recovery codes and retains the same user/roles/password. TOTP replacement retains
existing generation/session semantics, and the browser signs out after completion.
There is no final mandatory-factor disable operation.

Server checks include random single-use 120-second challenges, account/session/
pending-token/purpose/security-generation binding, exact HTTPS origin and RP ID,
user presence/verification, user-handle binding, signatures/counters, and global
credential-ID uniqueness. Cross-origin ceremonies are denied. Five failed proofs
and ten unexpired ceremonies bound retries; POST payloads are capped at 32 KiB.
Concurrent credential conflicts roll back factor/session changes, consume the
failed ceremony and produce a redacted audited failure. GETs do not initiate
ceremonies. Public key/counter metadata is stored; private keys stay with the
authenticator. Recovery and method transitions use existing audit/security rules.

The optional `c7f31a9b2e60` migration creates two tables and changes no existing
account. Downgrade refuses while any account selects WebAuthn. Both prior reviewed
schema revisions remain usable with the flag off. Monitoring's schema guard now
accepts this explicitly reviewed descendant without enabling monitoring.
`LINGAASYS_WEBAUTHN_ENABLED` defaults false; `.env.example` documents the opt-in
HTTPS values. No live `.env` was edited. Current HTTP development origins require
separately approved TLS/configuration before passkey rollout.

The My Account -> Security / 2FA panel exposes replacement controls only when the
server flag is on. Existing Settings directs passkey users to that supported
workflow. Login presents the selected factor plus the recovery-code alternative.
Recovery downloads are generated client-side once after successful replacement;
no real codes were generated or consumed for live users.

Details and exact request/response/error contracts:
[webauthn.md](contracts/webauthn.md),
[webauthn.openapi.json](contracts/webauthn.openapi.json).
The schema exporter forbids all database connections.

## Batch 4: architecture and implemented foundations

The existing Agent source was inspected before adding foundations. It already
has authorized enrollment, stable device identity, heartbeat/inventory,
retry/backoff, graceful service runtime, DPAPI/ACL protection, logging and visible
service lifecycle source. Its source was not changed or executed as a running
agent. Existing assignment/history APIs and employee master relationships remain.

New pure backend code validates bounded UTC intervals and a single device/session
context. It unions duplicate coverage, marks conflicts/gaps UNKNOWN, excludes
IDLE/OFFLINE/UNKNOWN from application usage, and refuses to infer attendance,
uptime, session length or employee productivity. DST and ambiguous applications
are covered. These functions are **not yet connected to collection APIs**; the
existing operator-import usage API still reports observation durations, not
verified active work.

Screenshot eligibility defaults off and checks policy expiry, consent expiry,
assignment identity, lock state, observation freshness, ACTIVE state and a
configurable idle threshold. Eligibility never captures an image. Allowed/
Restricted/Unwanted classification schemas explicitly report no enforcement.
Uninstall-intent validation checks device identity, 15-minute maximum expiry and
prior consumption, but does not issue tokens or implement transactional server
consumption. Production authorization/signing/transport remains required.

Custom designation, customer and employee-manager fields are missing master-data
capabilities, not duplicated into device records. ZKTeco is separately planned;
no connector or biometric import was implemented. Encrypted offline queues,
signed update/rollback and production installation tests remain pending.

See [endpoint-attendance-foundations.md](endpoint-attendance-foundations.md) for
the exact source map, data contract boundaries and separate activation checklist.

## Reports narrow-screen correction

Only the Reports table received a focused follow-up: a 760-pixel minimum table
width below 700 pixels, inside a labeled, keyboard-focusable horizontal scroll
region. The page itself fits the viewport. Desktop structure, filters, actions,
PDF and CSV behavior are unchanged. Final capture waits for responsive layout to
settle and verifies PNG width; the 390-pixel image is exactly 390 x 1244 pixels.

- Before: `apps/web/dist/phase4f-browser/reports-390.png`
- After: `apps/web/dist/four-groups/pdf/reports-390.png`
- Desktop/laptop: `reports-1366.png`, `reports-1024.png` in the after folder.

## Executed validation

Counts below are separate suites; focused suites overlap the full backend total.
No skipped test is counted as a pass.

| Check | Confirmed result | Evidence |
| --- | --- | --- |
| Complete backend | **531 passed**, 0 failed/errors/skipped; 14 existing FastAPI/Starlette deprecation warnings | `apps/web/dist/four-groups/backend.xml`, `backend.txt` |
| Focused WebAuthn | **22 passed**: real synthetic signatures, registration/assertion, origin/RP/UV/user handle, replay/expiry, wrong pending context, proof freshness, recovery, mandatory factor, rate/CSRF/body limits, rollback | `webauthn.xml` |
| Endpoint foundations | **25 passed** | `endpoint-foundations.xml` |
| Schema startup guard | **21 passed**; old schemas accepted only with optional gate off | `schema-guard.xml` |
| Agent + API protocol regression | **109 passed** (92 agent + 17 protocol); no install/start | `agent-regression.xml`, `agent-regression.txt` |
| Complete frontend | **126 passed**, 0 failed/skipped; four new native-browser serialization/context tests included | `frontend-tests.txt` |
| Private PostgreSQL | **12 passed**, no skips; migration upgrade/downgrade, model agreement, constraints, corrections, PDF, backup/restore, authorization/retention, WebAuthn persistence/recovery/downgrade guard | `apps/web/dist/four-groups/postgres.txt` |
| Native Chrome passkeys | **3 groups passed**, actual backend crypto, virtual CTAP2; password-first Dashboard landing and verified migration back to TOTP | `passkeys/results.json` |
| Branding Chrome | **17 captures passed**, plus two symbol crops | `branding/results.json` |
| Routing Chrome | **8 groups passed** | `routing/results.json` |
| Organization/device/all-route Chrome | **6 groups passed**; actual FastAPI with isolated memory DB; 20 routes at 1366/1024/390, 60 route screenshots | `routes/results.json` |
| Genuine PDF/CSV Chrome | **8 groups passed**; valid PDFs, filters, empty data, limits/retry, fresh-MFA rejection, audit counts, CSV and responsive table keyboard scroll | `pdf/results.json` |
| TypeScript, ESLint, Prettier | Passed; formatting checked across frontend TS/TSX/CSS and `.test.mjs` | commands recorded below; `prettier.txt` |
| Production build | Passed, 131 transformed modules | `apps/web/dist/four-groups-build` |
| Python dependency consistency | `pip check`: no broken requirements | verified command output |

The successful PostgreSQL run is
`dist/phase4d-pg-1226d4c1bbb54e4c98cc783f7c1227c3/`.
Its `browser/results.json` records **13 actual full-stack monitoring groups**,
162 requests, expected 200/201/204/401/403/404/409/422/503 statuses, zero browser
runtime errors, zero live API requests and **zero GET write statements**.
`backup-results.json` confirms matching rows/schema/ownership/ACLs and encrypted
media after native pg_dump/pg_restore. `security-results.json` confirms department
scope, cross-session denial, tenant-spoof denial, USB/Live View RBAC, retention and
audits. The private cluster was stopped in the runner's finally block.

Initial failures were resolved, not concealed: exact-revision assumptions were
updated for the optional descendant; the old PG browser harness now serves a
private build instead of requiring live Vite; its assertion for a previously fixed
Live View retry bug was corrected; frontend test imports and new lint globals
were updated; screenshot capture now waits for settled responsive geometry.
Automatic review rejected an early combined fixture/build command containing a
fixed test password. The replacement browser test generates its fixture password
in memory. No live credentials were involved. The final commands succeeded.

Reproducible commands (all fixture runners isolate writes):

```powershell
.\.venv\Scripts\python.exe -m pytest apps/api/tests -q -o addopts=
.\.venv\Scripts\python.exe apps/api/verify_phase4d_postgres.py
.\.venv\Scripts\python.exe -m pytest scripts/tests/test_db_revision.py -q
.\.venv\Scripts\python.exe -m pytest apps/api/tests/test_agent_protocol.py apps/agent/tests -q -o addopts=
node --test apps/web/tests/*.test.mjs
npm.cmd run typecheck --workspace apps/web
npm.cmd run lint --workspace apps/web
npx.cmd prettier --check 'apps/web/src/**/*.{ts,tsx,css}' 'apps/web/tests/*.test.mjs'
npm.cmd run build --workspace apps/web -- --outDir dist/four-groups-build
.\.venv\Scripts\python.exe apps/web/tests/verify_branding_correction.py
.\.venv\Scripts\python.exe apps/web/tests/verify_login_landing.py
.\.venv\Scripts\python.exe apps/web/tests/verify_passkey_integration.py
.\.venv\Scripts\python.exe apps/web/tests/verify_four_groups_integration.py
```

## Browser review

1. In the existing local website, hard-refresh at 100% zoom. Login should show
   the building hero without a duplicate logo and one original logo in the card.
2. Sign in privately with the existing password and TOTP. A fresh login should
   open Dashboard. Visit Reports, explicitly sign out and sign in again: Dashboard.
3. Refresh while signed in to an authorized page: it should remain there. An
   intentional deep link or recent expiry may restore that authorized route once.
4. At 390 pixels, open Reports with an existing non-empty dataset. Focus its
   results region and use arrow keys/touch to reach later columns. PDF and CSV
   retain current filters; PDF requires a recent MFA login.
5. Do not enable passkeys or migrate live data during ordinary review. Inspect
   `passkeys/registered-1366.png` and `passkeys/verify-1366.png` for the isolated
   workflow. Following separate rollout approval: fresh MFA -> My Account ->
   Security / 2FA -> current-factor proof -> Switch to passkey -> native prompt ->
   save new recovery codes privately -> sign in again with password + passkey.

## Remaining boundaries and rollback

- Physical phone/hybrid QR, hardware keys and browser/OS combinations remain
  untested. Chrome virtual-authenticator success is not a hardware certification.
- Passkey rollout needs separately approved TLS/origin configuration, migration,
  backup and account enrollment. Initial optional-MFA users enroll TOTP before
  switching. A bounded expired-challenge cleanup job remains operational follow-up.
- Do not disable the feature while accounts depend on it. Complete verified TOTP
  replacement or authorized recovery first; downgrade has a blocking guard.
- No production agent readiness claim: signed installer, Windows VM lifecycle,
  service-account DPAPI, offline spool, policy/consent collection, uninstall grant
  persistence/transport and signed updates still require implementation/testing.
- Reports still cover only actual persisted supported report types. No fictional
  attendance/activity/productivity or new monitoring activation was introduced.
- Roll back these local changes by reviewing the per-task diff/manifest; do not
  reset the entire dirty workspace. No automatic rollback or destructive command
  was run. Database downgrade/activation requires separate approval.

## Exact changed files

[Machine-readable task manifest](four-groups-changed-files.json) lists **50**
source, test and documentation files edited/added in this task, including resumed
batches. Files already had uncommitted work; the list does not attribute their
entire Git diff to this task. Ignored test/build/virtualenv artifacts are excluded.

- `apps/api/.env.example`
- `apps/api/app/core/config.py`
- `apps/api/app/core/monitoring_limits.py`
- `apps/api/app/domains/auth/recovery.py`
- `apps/api/app/domains/auth/router.py`
- `apps/api/app/domains/auth/service.py`
- `apps/api/app/domains/auth/webauthn_models.py`
- `apps/api/app/domains/auth/webauthn_router.py`
- `apps/api/app/domains/auth/webauthn_service.py`
- `apps/api/app/domains/monitoring/endpoint_foundations.py`
- `apps/api/app/domains/monitoring/foundation.py`
- `apps/api/app/main.py`
- `apps/api/export_webauthn_contract.py`
- `apps/api/migrations/env.py`
- `apps/api/migrations/versions/c7f31a9b2e60_webauthn.py`
- `apps/api/pyproject.toml`
- `apps/api/tests/test_endpoint_foundations.py`
- `apps/api/tests/test_hardening.py`
- `apps/api/tests/test_webauthn.py`
- `apps/api/tests_windows_postgres/phase4d_browser.py`
- `apps/api/tests_windows_postgres/phase4d_integration.py`
- `apps/api/tests_windows_postgres/test_phase4b_isolated.py`
- `apps/web/src/App.tsx`
- `apps/web/src/components/AdministrationPage.tsx`
- `apps/web/src/components/AuthPreview.tsx`
- `apps/web/src/components/GovernancePage.tsx`
- `apps/web/src/components/PasskeySecurity.tsx`
- `apps/web/src/components/Settings.tsx`
- `apps/web/src/components/auth-preview.css`
- `apps/web/src/components/operations.css`
- `apps/web/src/lib/api/client.ts`
- `apps/web/src/lib/routes.ts`
- `apps/web/src/lib/webauthn.ts`
- `apps/web/tests/account-ux.test.mjs`
- `apps/web/tests/authentication.test.mjs`
- `apps/web/tests/routes.test.mjs`
- `apps/web/tests/verify_branding_correction.py`
- `apps/web/tests/verify_branding_visuals.py`
- `apps/web/tests/verify_four_groups_integration.py`
- `apps/web/tests/verify_login_landing.py`
- `apps/web/tests/verify_passkey_integration.py`
- `apps/web/tests/verify_pdf_integration.py`
- `apps/web/tests/webauthn.test.mjs`
- `docs/contracts/webauthn.md`
- `docs/contracts/webauthn.openapi.json`
- `docs/endpoint-attendance-foundations.md`
- `docs/four-groups-changed-files.json`
- `docs/four-groups-implementation-results.md`
- `scripts/check_db_revision.py`
- `scripts/tests/test_db_revision.py`
