# LINGAASYS 360 MASTER AUDIT

Audit date: **10 November 2026, Asia/Kolkata**. Target review date: **10 December 2026**.

Scope: accessible V2 working tree, static architecture and contract review, and clearly attributed verification from the completed Phase 1 earlier in this conversation. **This audit did not execute application tests, contact a database, start a browser/application/service, build an artifact, or change application code.** Only this report was created. Runtime diagnostic proposals below require approval.

## 01. Executive Summary

LINGAASYS 360 is a substantial single-organization workforce administration foundation with a reusable Python Windows agent. It is not yet an operational employee-monitoring platform or a qualified commercial SaaS product. The developer's approximate 50% completion estimate cannot be independently substantiated: screens, database tables, imported records and actual endpoint collection represent different levels of completion.

The strongest existing capabilities are independent employee records, organization configuration, device assignments/history, password/TOTP authentication, role permissions, explicit department scope and administrative account workflows. Monitoring has a substantial operator-import/control-plane foundation, but the endpoint-to-telemetry link is missing. Attendance is manual; screenshots are imported; Live View cannot stream.

The fixed counting ledger in section 04 contains **30 capability modules: 6 IMPLEMENTED, 18 PARTIAL, 5 MISSING, 1 NOT VERIFIED, 0 classified BROKEN as an entire module**. These are scoped capability counts, not a completion percentage. Six source-confirmed requirement/security/recovery contract defects are recorded as D01–D06. Unverified reports and missing release evidence are separately recorded as risks, not counted as proven runtime defects.

The completed Phase 1 recorded **147 frontend tests and 700 Python tests passing**, plus typecheck, lint and targeted quality checks. Those results were obtained earlier, not rerun for this audit. They do not establish PostgreSQL locking, installed-service reliability or browser visual correctness.

Top five release blockers:

1. Enrollment permits reuse of employee-bound authorizations, contrary to the requested one-time endpoint authorization; PostgreSQL redemption races remain unproven.
2. Production absolute-session enforcement is absent from the current environment-gated implementation.
3. Backup/restore guardrails exclude the current repository schema.
4. The existing EXE is an unsigned lab executable; signed installer, LocalService credential sharing and Windows lifecycle acceptance are missing.
5. The monitoring/attendance product promise is disconnected from endpoint collectors, reliable delivery, identity reconciliation and enforced retention.

A narrowly defined **10–20 device internal management pilot** may be feasible by 10 December with two experienced engineers, QA support, immediate VM/signing access and explicit scope cuts. Full monitoring, live video, commercial licensing and validated 250+ device production readiness are not credible commitments within the available window. See section 28.

## 02. Project Identity and Existing Technology Stack

Repository manifests identify `lingaasys360-v2`, with API/agent versions `0.1.0`. Employee 360 is also an employee-profile experience; the reported WorkPulse/other branding history is not established by the manifests. No V1 production environment was used.

| Layer | Repository evidence | Resolved/local metadata observed |
| --- | --- | --- |
| Web | `apps/web/package.json:17` | React/React DOM 19.3.0; TypeScript 5.8.3; Vite 6.4.3; ESLint 9.39.5 |
| UI helpers | Same manifest; `src/components/ui.tsx` | Custom React/CSS/SVG components; `qrcode`; no chart framework required by the manifest |
| API | `apps/api/pyproject.toml:12` | Python 3.12 workspace; FastAPI 0.143.0; Starlette 1.8.0 |
| Persistence | `app/core/database.py`; API manifest | SQLAlchemy 2.1.4; Psycopg 3.3.6; PostgreSQL intended; actual server version NOT VERIFIED |
| Migrations | `apps/api/migrations/versions` | Alembic 1.20.0; 12 source migrations, one linear head `e6b4a92f7c31` |
| Security | `app/core/security.py`; auth domains | Argon2 via pwdlib; opaque hashed sessions; Fernet via cryptography 45.0.7; WebAuthn 2.6.0 |
| Agent | `apps/agent/pyproject.toml`; `src/lingaasys_agent` | Python; pywin32 312; psutil 7.2.2; no Go agent source found |
| Packaging | `apps/agent/pyinstaller.spec`; Windows `.wxs` | PyInstaller 6.22.3; WiX v4 source; no compiled MSI found |
| Tests | Project tests and Phase 1 report | pytest, Node test runner, ASGI/SQLite fixtures; separate guarded PostgreSQL/browser scripts |
| CI | `Jenkinsfile` | Linux shell pipeline, checks, release packaging and remote test-release transfer stages |

JavaScript versions above come from `package-lock.json`; Python versions were read through installed-distribution metadata without importing the application. Requirements use ranges; no Python lockfile was found. Installed metadata is not evidence of production deployment. No framework migration is recommended.

## 03. Repository and Directory Structure

Root: `C:/Users/Admin/Documents/LingaaSys360`. Branch: `main`; local/remote references observed: `main`, `origin/main`, `origin/HEAD`. HEAD: `2e63a3ba5f1982331e70466ad3692e353ac772bc`.

Starting Git status: **98 modified tracked files, 140 untracked status entries**. A read-only SHA-256 snapshot covered 387 accessible tracked/untracked, non-ignored files. The report did not exist at the start. Pre-existing work includes the Phase 1 repairs, auth/monitoring/governance additions, migrations, frontend work, Windows tooling, reference assets and backups. No applicable `AGENTS.md` was found in the searched locations.

```text
LingaaSys360/
├── apps/web/
│   ├── src/App.tsx, navigation.ts, main.tsx
│   ├── src/components/                 product and account workspaces
│   │   └── monitoring/                manual/imported monitoring UI
│   ├── src/lib/api/                    authenticated clients
│   ├── src/lib/                        routes, sessions, dates, WebAuthn
│   ├── src/data/operational.ts         API-backed in-memory caches
│   ├── tests/                          18 Node test files + browser scripts
│   └── scripts/                        unit discovery and asset tooling
├── apps/api/
│   ├── app/core/                       config, DB, security, errors, audit
│   ├── app/domains/                    auth/admin/devices/departments/etc.
│   ├── app/models/entities.py          core entities
│   ├── app/domains/monitoring/models.py additive monitoring entities
│   ├── migrations/versions/            12 migrations
│   └── tests/, tests_postgres/, tests_windows_postgres/
├── apps/agent/
│   ├── entrypoint.py, pyinstaller.spec
│   ├── src/lingaasys_agent/            identity, transport, heartbeat, runtime
│   │   └── windows/                    SCM adapter and ACL verification
│   ├── packaging/windows/              WiX source and instructions
│   ├── scripts/build_windows.ps1
│   └── tests/
├── scripts/                            dev launchers, schema/backup/test tools
├── docs/                               designs, contracts, historical results
├── backups/                            pre-existing recovery copies
├── Jenkinsfile, package.json, package-lock.json
└── ignored local state                 .venv, node_modules, dist, private config
```

Detailed dependency/build-artifact review was excluded, except lock metadata and the agent artifact relevant to release readiness. `apps/api/.env` is **inaccessible: NOT VERIFIED**. No permission escalation or secret extraction was attempted. Protected `.local-recovery` contents remain NOT VERIFIED from the earlier access restriction.

No Docker/Compose, reverse-proxy deployment configuration, Go agent, task-worker framework, tenant/licensing service or automatic updater was found in the accessible project source inventory. This is a repository finding, not proof that no external infrastructure exists.

Recent history includes V2 Windows migration preservation (`2e63a3b`), consolidated portal/agent foundations (`7e2d41d`) and earlier authentication/SMTP hardening. Historical reports can disagree with current source; they are not completion certificates.

## 04. Existing Application Module Tree

Status rules: IMPLEMENTED means the named narrow capability exists across relevant local layers and has earlier fixture evidence. PARTIAL means material dependencies are incomplete. MISSING means no operational implementation was found. NOT VERIFIED means source exists but the specific deployment/user claim cannot be established. BROKEN requires evidence of a failing intended flow; the two reported authentication issues are not automatically classified that way.

```text
LINGAASYS 360 — actual source structure
├── Organization
│   ├── M01 Company profile/branding [IMPLEMENTED]
│   ├── M08 Departments/hierarchy [PARTIAL: flat CRUD only]
│   ├── M02 Independent employee directory/CRUD [IMPLEMENTED]
│   ├── M03 Device assignment/history [IMPLEMENTED]
│   └── M09 Employee 360 [PARTIAL]
├── Access and administration
│   ├── M04 Password/TOTP sessions and recovery codes [IMPLEMENTED]
│   ├── M05 RBAC and explicit flat department scope [IMPLEMENTED]
│   ├── M06 Administrative users/roles [IMPLEMENTED]
│   ├── M25 Passkey rollout/real authenticator experience [NOT VERIFIED]
│   ├── M20 Audit/retention operations [PARTIAL]
│   └── M24 SMTP/notifications [PARTIAL]
├── Operations and monitoring
│   ├── M07 Dashboard [PARTIAL]
│   ├── M10 Device inventory/health [PARTIAL]
│   ├── M11 Attendance records/corrections [PARTIAL]
│   ├── M12 Activity [PARTIAL]
│   ├── M13 Applications/domains/USB observations [PARTIAL]
│   ├── M14 Productivity classification [PARTIAL]
│   ├── M15 Screenshots [PARTIAL: imports/storage]
│   ├── M16 Live View [PARTIAL: control records only]
│   ├── M17 Policies [PARTIAL: configuration]
│   ├── M18 Alerts [PARTIAL]
│   └── M19 Reports [PARTIAL]
├── Windows endpoint
│   ├── M21 Agent identity/enrollment/inventory/heartbeat [PARTIAL]
│   ├── M22 EXE/MSI delivery [PARTIAL]
│   ├── M23 Authorized uninstall [PARTIAL]
│   ├── M26 Durable offline telemetry queue [MISSING]
│   └── M27 Secure automatic updates/rollback [MISSING]
└── Future product requirements
    ├── M28 Tenant/customer isolation [MISSING]
    ├── M29 Licensing/subscriptions/entitlements [MISSING]
    └── M30 Shift/calendar/correction-approval engine [MISSING]
```

The following ledger defines the count; sub-items in later inventories are not added again.

| ID | Module | Status | Primary evidence and remaining boundary |
| --- | --- | --- | --- |
| M01 | Organization profile/branding | IMPLEMENTED | `settings/router.py:68,93,117`; `entities.py:550`; isolated organization tests; production storage not accepted |
| M02 | Independent employee directory/CRUD | IMPLEMENTED | `devices/router.py:580,735,798,932`; employee model and API tests |
| M03 | Assignment/history | IMPLEMENTED | `entities.py:234`; assignment APIs and workflow tests; PostgreSQL concurrency not proven |
| M04 | Password/TOTP sessions | IMPLEMENTED | `auth/router.py:191,309,324,459`; password/TOTP/session tests; D02 still limits production policy |
| M05 | RBAC/flat department scope | IMPLEMENTED | `auth/dependencies.py:25`; `department_scope.py`; scope/security tests; no tenant/hierarchy inference |
| M06 | Administrative users/roles | IMPLEMENTED | `admin/router.py:220,394,531`; governance role APIs and tests |
| M07 | Dashboard | PARTIAL | `Dashboard.tsx`; `monitoring/router.py:79`; real counts, no endpoint activity feed |
| M08 | Departments/hierarchy | PARTIAL | `departments/router.py:48`; `entities.py:192`; flat model, no parent/child authorization |
| M09 | Employee 360 | PARTIAL | `EmployeeDetail.tsx:579,625,689`; independent identity/device panels; several modules are scoped links/placeholders |
| M10 | Inventory/health | PARTIAL | `devices/router.py:441`; `directory.py`; basic reported metadata and category conflict D04 |
| M11 | Attendance | PARTIAL | `foundation_router.py:236,321,366`; manual records/history, no collection/approval engine |
| M12 | Activity | PARTIAL | `monitoring/router.py:27`; imported intervals and explicit sample preview, no collector |
| M13 | Application/domain/USB observations | PARTIAL | `foundation_router.py:435,478,484`; import/read schemas; no endpoint/browser collector |
| M14 | Productivity | PARTIAL | `productivity/service.py:137`; administrative classification, not measured performance |
| M15 | Screenshots | PARTIAL | `foundation_router.py:701,751,792,829`; encrypted imported media only |
| M16 | Live View | PARTIAL | `foundation_router.py:908,963,979,1013`; start rejects streaming |
| M17 | Policies | PARTIAL | `policies/router.py:39`; explicit `configuration_only` |
| M18 | Alerts | PARTIAL | `governance/router.py:366,470`; manual evaluation and lifecycle, no scheduler |
| M19 | Reports | PARTIAL | `governance/router.py:62,645`; operational reports/PDF, no complete monitoring report suite |
| M20 | Audit operations | PARTIAL | `core/audit.py`; governance audit queries; no demonstrated immutable archive/purge service |
| M21 | Agent core | PARTIAL | `metadata.py:34`; `heartbeat.py`; `windows/service.py`; no installed-service acceptance |
| M22 | Packaging | PARTIAL | `pyinstaller.spec:22`; WiX source; EXE present, MSI absent |
| M23 | Authorized uninstall | PARTIAL | `devices/service.py:149`; agent `uninstall.py`; MSI bypasses application authorization |
| M24 | SMTP/notifications | PARTIAL | `settings/router.py:288,365`; configured delivery test only; automatic alerts/email OTP unavailable |
| M25 | Passkeys | NOT VERIFIED | `webauthn_service.py:44`; `web/src/lib/webauthn.ts:22`; implementation/tests exist, effective config and physical ceremony unknown |
| M26 | Offline queue | MISSING | Agent metadata reports literal queue depth zero; no durable event delivery component |
| M27 | Secure updater | MISSING | Artifact download/build are not an update protocol |
| M28 | Tenant isolation | MISSING | Single organization; monitoring rejects tenant selectors at `foundation.py:74` |
| M29 | Licensing | MISSING | No license, subscription or entitlement model/API found |
| M30 | Shift/approval engine | MISSING | No holiday/shift/approval domain found; manual overnight timestamp validation is separate |

Paths shortened to a domain filename in this table are under `apps/api/app/domains`; core entities are `apps/api/app/models/entities.py`. Frontend paths are under `apps/web/src`.

## 05. Proposed Production Module Tree

**PROPOSED architecture; none of these labels establishes implementation.** Retain the existing React/FastAPI/PostgreSQL/Python foundations.

```text
LINGAASYS 360 — proposed production organization
├── Console
│   ├── Overview: scoped inventory, health, alert summaries
│   ├── Organization: departments, employees, assignment history
│   ├── Employee 360: same identities and scoped module views
│   ├── Workforce: attendance, schedules, corrections/approvals
│   ├── Authorized monitoring: activity, apps/domains, screenshots, USB
│   └── Governance: policies, alerts, reports, audit, account security
├── API and services
│   ├── Authentication, authorization and organization ownership
│   ├── Enrollment/credential/uninstall lifecycle
│   ├── Versioned telemetry ingestion and idempotent acknowledgements
│   ├── Event-time identity/session reconciliation
│   └── Bounded query/export, operational readiness and rate limits
├── Windows endpoint
│   ├── Noninteractive service: identity, transport, queue, policy, health
│   ├── Visible per-user session component: input/foreground/capture gates
│   ├── Authenticated, session-bound local IPC
│   └── Signed installer; later signed updater and recovery
├── Data and operations
│   ├── PostgreSQL with reviewed constraints/indexes/ownership
│   ├── Private media storage + lifecycle metadata (after volume evidence)
│   ├── Retention, aggregation, alert/notification jobs and bounded queues
│   └── Backup/restore, secrets, observability, approved release pipeline
└── Later commercial plane
    ├── Explicit customer/tenant isolation model
    ├── Licensing/entitlements and customer administration
    └── Tenant-aware storage, audits, jobs and support controls
```

Do not introduce tenants by adding a request header to currently unscoped queries. Decide isolated customer deployments versus a reviewed shared tenancy architecture before commercial implementation. Do not run interactive capture from Session 0; Microsoft documents service/user-session separation and ACL-protected IPC in [Interactive Services](https://learn.microsoft.com/en-us/windows/win32/services/interactive-services).

## 06. Completed Features

The six IMPLEMENTED ledger entries are reusable within their stated scope. Employee queries originate from the Employee entity, so an employee without a device can remain in the directory/profile. Assignment records carry independent employee/device/department identifiers and closing timestamps. Optional names and displayed Employee ID are not device identity.

Password/TOTP flows distinguish pending challenges from authenticated sessions. Password hashing, factor verification, recovery codes, logout/revocation and account-security generations exist. Permission checks are server-side and separate from explicit department scope. Branding/profile and administrative CRUD use actual persistence APIs rather than fictional list counts.

Earlier Phase 1 tests support these narrow claims; live PostgreSQL and installed-agent workflows remain separate acceptance gates. Neither the earlier fictional counts nor dashboard existence was used to infer live deployment completeness. Current operational caches start empty (`web/src/data/operational.ts:90`) and hydrate from APIs; `sampleActivity()` is an explicitly labelled illustration, not telemetry.

## 07. Partially Completed Features

The 18 PARTIAL entries in section 04 fall into four connected groups:

| Group | Reusable implementation | Missing operational link |
| --- | --- | --- |
| Console/organization | Dashboard counts, flat departments, Employee 360 and inventory | Authoritative consistent categories, hierarchy if required, unified history and IST display |
| Workforce/monitoring | Manual attendance, imported observations, classifications, private screenshots, Live View control records | Collectors, user/session identity, reliable delivery, attendance rules and actual streaming |
| Governance | Stored policies, alert lifecycle/evaluation, reports, audit and SMTP configuration | Runtime policy enforcement, scheduled evaluation/delivery, business retention and recovery operations |
| Endpoint delivery | Enrollment, credentials, heartbeat, service adapters, EXE/WiX sources, uninstall grants | Signed MSI, installed-service qualification, integrated removal/deregistration and field recovery |

Do not discard these components. Their authorization, input validation, idempotency and honest capability contracts provide useful foundations. Redesign should focus on missing boundaries, duplicated status/time logic and operational ownership rather than replacing frameworks or redesigning unrelated screens.

## 08. Missing Features

Five top-level modules are MISSING in the ledger: durable offline delivery, secure automatic updates/rollback, tenant isolation, licensing/entitlements and a shift/calendar/approval engine.

Additional missing sub-capabilities belong to existing PARTIAL modules and are not double-counted: active/idle and session collectors, foreground application collection, browser integration, scheduled screenshot capture, USB collection, endpoint consent for Live View, video transport, background aggregation/retention/notification workers, applied SCM failure recovery and installer acceptance.

No publicly supported passwordless login was found: existing passkeys are password-first second-factor/replacement ceremonies. Email OTP routes explicitly return disabled errors (`auth/router.py:117,359`). Automatic application/URL blocking and remote service control are not operational merely because policy action fields or navigation destinations exist.

## 09. Broken Features and Bugs

Six source-confirmed contract defects/gaps are counted; see section 25 for severity, impact, dependencies, effort and proposed validation:

| ID | Confirmed issue | Evidence |
| --- | --- | --- |
| D01 | Employee enrollment authorizations are reusable despite the requested single-use contract | `devices/service.py:89,276`; `tests/test_employee_agent_security.py:26` explicitly expects multiple uses |
| D02 | Absolute-session deadline is not enforced for production environments | `auth/service.py:181–209` returns no deadline outside the narrow Windows development gate |
| D03 | Guarded backup/restore excludes the current source schema | `scripts/backup_local_database.py:24–27,120,438` versus repository head `e6b4a92f7c31` |
| D04 | Offline grouping includes never-connected/stale devices despite the required distinct definitions | `devices/directory.py:138`; `web/src/lib/device-dashboard.ts`; row status differs from grouping |
| D05 | Required IST display/query semantics are inconsistent | `Dashboard.tsx:164`, `Devices.tsx:461`, `monitoring.ts:84`, `AttendanceEditor.tsx:33`, `governance/pdf.py:83` |
| D06 | Removed EC identifier is still displayed in device/search surfaces | `DeviceDetailsDrawer.tsx:247`; `GlobalSearch.tsx:67` |

These are static requirement/security/recovery-contract findings, not six freshly reproduced runtime exceptions or six demonstrated exploitable vulnerabilities. No complete module is labelled BROKEN solely from an unavailable environment.

The reported inability to disable mandatory MFA follows explicit policy; passkeys have multiple deliberate rollout gates. Neither is proven to be a missing endpoint. The earlier nine agent, four frontend-contract and one schema-head test failures were repaired in Phase 1; they must not be reported as current unresolved failures.

## 10. Frontend and Typography Audit

The application uses a hash router implemented through `App.tsx`, `navigation.ts` and `lib/routes.ts`, with employee/department/device context encoded in route helpers. Shared `ui.tsx`, Skeleton, Toast, table/form classes and CSS variables are reusable. React/CSS/SVG implement widgets without a separate chart engine. Server-backed directories support pagination; older list endpoints/caches still load unbounded collections.

| Area | Static finding | Assessment/action |
| --- | --- | --- |
| Font files | `styles.css:1–13` uses system UI/Segoe UI fallbacks; no frontend `@font-face` or bundled font files found | No evidence of missing custom-font downloads; platform glyph/weight differences remain possible |
| Encoding | All scanned `.ts`, `.tsx`, `.css` files under `src` decode as UTF-8; sampled replacement/mojibake sequences absent | Do not confuse PowerShell default decoding with a product defect; full visual glyph verification still needed |
| Weights | 600/650/680/750/760/800 used across styles; `font-synthesis: none` | Nonstandard intermediate weights map differently by available font; source variation confirmed, visual harm unproven |
| Cascade | `main.tsx:6–10` loads base, dark, operations, product, enterprise CSS; component styles add more rules | Repeated sidebar/table/control selectors and `!important` increase cascade complexity; inspect computed styles before consolidation |
| Text sizing | Base captions, 11px labels and dense table text; `styles.css:181`, `enterprise.css:187–200` | Review readability/zoom; small text is not proof of blur |
| Transforms | Navigation text translates during expansion (`product.css:55,106,125,150`); decorative 3D at `760` | Fractional compositing can be a diagnostic candidate; the 3D example is a pseudo-element, not demonstrated body-text distortion |
| Raster logo | `enterprise.css:25–58` crops/scales PNG using fractional widths/offsets | Logo lettering may resample at particular sizes/DPR; distinct from DOM typography |
| Smoothing/shadows | Font smoothing and optimizeLegibility set at `styles.css:51`; background blur exists | No global CSS zoom or global text-blur/text-shadow cause was established |
| Overflow/layout | Ellipsis, hidden sidebar widths, responsive grids and wrapping rules exist | Verify truncation and alignment at 320/768/1024/1440px and 200% zoom |
| Accessibility | Skip link, focus styles, labelled controls, status/alert messages and reduced-motion rules exist | Keyboard, screen reader, contrast, touch and modal-focus acceptance NOT VERIFIED |
| Themes/browser support | Light/dark variables and modern CSS (`color-mix`, mask/backdrop effects) | Chromium/Edge/Firefox and dark-mode computed rendering NOT VERIFIED |

**SCREENSHOT OR BROWSER TEST REQUIRED** for blur, clipping, baseline alignment, DPI, browser zoom and computed font fallback. Proposed diagnostic, not executed: use anonymized fixtures in Edge/Chrome/Firefox; compare 100/125/150% Windows scaling and browser zoom; inspect rendered fonts, weights, bounding boxes, transforms and contrast; capture only authorized fixture pages. No real employee screenshots are required.

Recommended single design system: extend the existing CSS-token and shared-component system, keep the current system font stack, standardize 400/500/600/700 weights, 14–16px body/control text and 1.4–1.5 line height, and one spacing/status/table/form vocabulary. Consolidate proven conflicts after visual evidence; do not install a second UI framework or rewrite pages for novelty.

## 11. Authentication, MFA and Passkey Audit

### Existing control chain

`AuthPreview/Settings/AdministrationPage -> lib/api/client.ts -> auth/admin routers -> auth service/state -> User/AuthSession/PendingAuthentication/TotpEnrollment/RecoveryCode/WebAuthn tables`.

Passwords use Argon2 through pwdlib (`core/security.py:15–23`). Sessions use random opaque tokens stored hashed, not JWTs with an assumed refresh-token flow. Cookie mode uses HttpOnly/SameSite Strict and Secure outside development/test; unsafe cookie-authenticated requests require allowed Origin and a custom header (`auth/dependencies.py:25`). Logout revokes sessions. Idle checks, account state, security generation and fresh-MFA gates exist. D02 concerns the separate production maximum lifetime. Login rate limits are process-local (`auth/router.py:61,195`); distributed lockout/abuse behavior needs qualification. Administrative recovery/password reset exists; public self-service reset is not established.

### Known issue A: authenticator cannot be disabled

| Layer | Evidence | Conclusion |
| --- | --- | --- |
| Frontend | `Settings.tsx:86,674` hides Disable when `is_super_admin || two_factor_required`; handler at `341` | Optional-account disable UI exists; mandatory-account replacement-only presentation is intentional |
| Client/API | `client.ts:835` posts `/auth/totp/disable`; route `auth/router.py:538` exists | Not a missing endpoint |
| Reauthentication | Route uses `require_recent_account_security`; handler submits a six-digit TOTP | Recent verification/current-code checks exist; a reused TOTP step can be rejected |
| Backend | `auth/service.py:706–753` rejects mandatory accounts with `409 mfa_required` | Do not bypass this policy to make a button work |
| Persistence | Optional disable sets disabled timestamp, clears pending setup/recovery codes, changes method and invalidates security while preserving permitted password-strength session | State transitions are implemented; current user's state NOT VERIFIED |
| Recovery | `admin/router.py:671,722`; `auth/recovery.py:20` | Reset/enrollment removal differs from dropping the MFA requirement; required accounts must re-enroll |

Proposed workflow: show why disabling is unavailable; keep verified replacement available; optional accounts require fresh authentication plus current factor before disabling; revoke old evidence and audit the change. Lost-factor recovery must follow authorized admin/root recovery, verify account ownership, revoke sessions/factors and require enrollment when mandatory. Do not introduce a master bypass. Confirm the affected account type and the sanitized error code before classifying a defect.

### Known issue B: passkeys do not work

Source implements password-first WebAuthn, separate from TOTP (`webauthn_router.py:147`; `webauthn_service.py:181,206,279`). It generates random 120-second, account/session/pending-bound challenges, locks/consumes them, requires user verification, validates origin/RP/challenge/signature/counter and stores public credentials. Verified replacement revokes old evidence atomically. Browser ceremonies use `navigator.credentials.create/get` and base64url conversions. Synthetic ceremony tests exist; a physical authenticator is not proven.

| Gate | Static evidence | Failure diagnosis permitted by source |
| --- | --- | --- |
| Rollout | `core/config.py:22`: disabled by default | Disabled capability/503 is expected if not explicitly enabled; actual `.env` is inaccessible |
| Browser | `lib/webauthn.ts:22` explicitly requires HTTPS, secure context, PublicKeyCredential and credentials API | HTTP loopback is deliberately rejected even if the browser treats it as secure |
| RP/origin | `webauthn_service.py:44` requires configured HTTPS origin hostname equal RP ID and origin included in CORS allowlist | Turning on only the flag cannot work with the default HTTP CORS list and HTTPS WebAuthn origin |
| Schema | `webauthn_router.py:20` checks approved revision | Database revision is NOT VERIFIED; no migration was executed |
| Existing factor/proof | `PasskeySecurity.tsx:41,108`; fresh-MFA dependencies in WebAuthn router | Registration is a verified method-switch flow, not arbitrary anonymous registration |
| Physical ceremony | Browser/hardware, cancellation, transport and signature state | NOT VERIFIED; exact user-visible failure cannot be identified without approved diagnostics |

Origin/RP and authenticator verification principles are described in the [W3C WebAuthn specification](https://www.w3.org/TR/webauthn-3/); the application additionally imposes its own stricter HTTPS rollout gate. Do not relax it as a shortcut.

Proposed diagnostic: first inspect sanitized capability/status codes and the approved origin/RP configuration without secrets; then, with approval, use a disposable HTTPS fixture account and a physical authenticator to register, sign in, cancel, replay a consumed challenge, try wrong origin/RP, revoke, restart and recover. No live account factor is to be replaced merely for this audit. Phone/hybrid QR choices belong to the browser, not an invented app QR login.

## 12. Employee and Department Management

The implemented relationship is a single organization context -> flat Department -> independent Employee -> zero/many current Devices through DeviceAssignment. Devices exist independently. Employee code is the human Employee ID; UUID is stable API identity. `entities.py:192,202,234` supports this without deriving employees from device lists.

| Concern | Observed behavior / limit |
| --- | --- |
| Department CRUD/search | API-backed directory and edit/dependency checks; no parent_id or manager employee FK |
| Employee create/edit | Separate APIs, categories and source/destination department scope checks (`devices/router.py:735,798`) |
| Department transfer | Repository prevents transfer while active assignments exist; historical records retain event-time department |
| Deactivation | Active device assignments block employee deactivation (`devices/router.py:825`); no complete HR lifecycle engine |
| Assignment | Partial unique index allows one active employee assignment per device; prior assignment rows are closed, not overwritten |
| Multiple devices | Supported; employee enrollment applies a five-endpoint allowance; not a general commercial licensing limit |
| Shared device | Sequential reassignment is representable; simultaneous users/employees are not resolved by the single active-assignment model |
| Historical monitoring | `foundation.py:215` selects exactly one event-time assignment and rejects intervals crossing assignment boundaries |
| Department authorization | Explicit user-department assignments; unknown/null/unassigned scope generally root-only; no inherited hierarchy |
| Employee 360 | Loads employee without requiring devices; scoped route helpers preserve employee/department/device context |
| Identity inconsistency | EC remains in selected device/search displays (D06); no schema deletion is proposed during audit |

A future shared-device design needs authenticated user-session identity and event-time association, not hostname or OS username guessing. Do not reassign historical monitoring to an employee's current department on read. Cross-department reassignment/concurrent imports still require approved PostgreSQL tests.

## 13. Attendance Tracking Audit

Current path: `MonitoringDirectory/AttendanceEditor -> /attendance/records -> AttendanceWrite/AttendanceEntry -> revisions/audit -> scoped reads/CSV`. It records authorized manual attendance, not employee self-service punch events or agent-detected presence (`foundation_router.py:236,321,366,400`; `models.py:25`).

| Requirement | Actual implementation |
| --- | --- |
| Check-in/out | Manual timezone-aware timestamps; no dedicated endpoint-verified punch collection |
| Missing checkout | Manual `incomplete` state supports clock-in only; no automatic shutdown reconciliation |
| Overnight | Manual entry may span midnight up to 36 hours; clock-in's local date must match work_date (`foundation_schemas.py:40–73`) |
| Duplicates/concurrent correction | Unique employee/work_date; revision/expected_revision and row locks; PostgreSQL execution not repeated here |
| Corrections | Reason, revision snapshot and audit exist; changes are direct, not a separate approval workflow |
| Department/date filtering | Employee/department/work-date/status filters, pagination, CSV; daily/range views can include weekly/monthly ranges |
| Calendar/payroll summaries | No holiday, weekly-off, late/early, shift roster, payroll or approved rollup engine |
| Boot/shutdown/login/logout | No operational endpoint collectors |
| Active/idle/break/first/last | Imported activity/pure accounting exists separately; it is not attendance truth |
| Sleep/offline/unexpected shutdown | No durable session/event reconciliation; absence must remain unknown, not auto-absent |
| Multiple shifts/sessions/users | One attendance record/day and no session mapping are insufficient for multiple shift blocks/shared devices |
| Timezone | Per-record IANA timezone is validated; frontend default currently follows browser timezone (D05) |

Historical work 09:30–18:30 and lunch 13:30–14:30 were not found as an active schedule configuration. They require business confirmation, effective dates, holiday/weekly-off policy, grace rules and overnight handling; do not hardcode them or deduct lunch twice.

**Five distinct measures:** heartbeat online time describes device connectivity; login time describes an OS session; active time describes observed input; idle time describes observed inactivity; recorded attendance is an approved business record. None is interchangeable. Pure `endpoint_foundations.py:69` deliberately returns no inferred attendance or productivity score.

Proposed state machine, not implemented:

```text
unobserved -> observed session -> candidate work interval
    |               |                    |
    +-- gap/sleep/offline -> unknown coverage
                                         |
candidate intervals -> open day -> complete / incomplete -> review
                                             -> correction requested
                                             -> approved or rejected revision
```

Use immutable event IDs, device/session/employee/assignment identities, occurred_at plus received_at, UTC instants and an explicit local work_date. Deduplicate before aggregation; close intervals only from reliable events or bounded evidence; retain gaps/conflicts as unknown. Union overlapping coverage across sessions/devices without double counting, attribute shared-device events only with verified identity, and keep correction overlays separate from source observations. Recompute versioned summaries for late offline events and retain who approved each correction. Automatic late/early/absence decisions depend on an approved effective-dated schedule. No such state machine was added by this audit.

## 14. Windows Agent Discovery

**An agent already exists.** Reuse the Python implementation. No Go implementation was found, and a rewrite would duplicate protocol, credential, packaging and test work before establishing a measured need.

| Capability | Source and actual state |
| --- | --- |
| Identity/enrollment | Random persisted device UID, enrollment requests, server-issued credentials; `identity.py`, `enrollment.py`, `state.py` |
| Authentication/transport | Dedicated agent credential scheme; TLS validation, redirect rejection, response/resource bounds; `transport.py`, `config.py:51` |
| Basic inventory | Hostname, OS/version, architecture, agent version, local IPs and diagnostics; `metadata.py:34`; not full hardware/software inventory |
| Heartbeat | Console/service loops, configurable interval, retry/backoff/jitter and rejected-credential handling; `heartbeat.py:28`, `service_runtime.py` |
| Service adapter | pywin32 SCM class and start/stop/restart/status/removal helpers; `windows/win32_service.py`, `windows/service.py:80` |
| Recovery | Runtime stop-aware waits and network retry exist; `ServiceRecoveryPolicy` at `service_runtime.py:18` is descriptive, not applied SCM failure actions |
| Credentials | Machine-scope DPAPI, UI forbidden, bounded file reads; `credentials.py:53`; administrator-to-LocalService sharing NOT VERIFIED |
| ACLs/config | Service startup checks state/log/file ACLs and junction/symlink traversal; `windows/security.py:9`, `windows/service.py:49` |
| Logging | Structured UTC output, redaction and bounded rotation; `logging_config.py` |
| Collection | No operational user input/session/app/browser/screenshot/USB collector found |
| Policy/queue | Metadata literally reports `policy_sync_status: not_supported` and `queue_depth: 0` (`metadata.py:48–49`); not a working policy/queue subsystem |
| Updates | No download-verify-stage-switch-health-confirm/rollback component |

Target design: service owns device credentials, authenticated transport, durable queue, policy validation and health. A visible per-user process handles only approved interactive-session observations and capture eligibility. Authenticate IPC endpoints, restrict pipe ACLs, bind messages to session/assignment identity and reject cross-session impersonation. Handle lock/unlock, fast user switching, multiple sessions, sleep, disconnect and secure-desktop boundaries explicitly. [Microsoft's service guidance](https://learn.microsoft.com/en-us/windows/win32/services/interactive-services) supports separate user-session interaction rather than a service directly interacting with the desktop. No interactive component was installed or implemented here.

## 15. Agent Installer and EXE Readiness

An existing **8,779,551-byte executable** is present at `apps/agent/dist/windows/LingaaSys360Agent-0.1.0-x64.exe`. It is a packaged agent executable, **not proof of an installer**. No `.msi` or `.msix` artifact was found in that artifact tree. The earlier read-only assessment returned `NotSigned` and no installed LingaaSys360Agent service; neither signature nor SCM state was re-queried during this audit.

| Area | Evidence / readiness |
| --- | --- |
| EXE pipeline | `apps/agent/scripts/build_windows.ps1:25–74` creates a build venv, installs dependencies, tests, invokes PyInstaller and writes a draft manifest; not executed |
| Entrypoint | `entrypoint.py` imports package main; frozen no-argument Windows path dispatches SCM; corrected mock tests exist |
| Hidden imports | `pyinstaller.spec:22–29` includes servicemanager, win32service, win32event, win32serviceutil and psutil; do not repeat the old missing-import finding |
| MSI source | `packaging/windows/LingaaSys360Agent.wxs:3–30` specifies per-machine automatic LocalService install/control and MajorUpgrade |
| Package identity | UpgradeCode is placeholder-like and must be reviewed before first durable distribution |
| State ACLs | WiX state/log ACL declarations exist; retained folders are Permanent; native installation/repair semantics NOT VERIFIED |
| Signing/trust | No demonstrated signing/timestamping gate; EXE label/hash is not publisher trust |
| Lifecycle | Fresh install, reboot, physical outage, service crash, repair, silent uninstall, upgrade/downgrade and rollback NOT VERIFIED |
| Toolchain | Earlier audit found no WiX/dotnet on PATH; current tool availability was not probed or changed |

Do not run the build script during this audit: it installs dependencies and produces artifacts. Required approval-gated lab: clean Windows VM snapshot, reviewed package identity and certificate, visible signed install, exact binary path/ACLs, admin enrollment -> LocalService decryption, boot-before-network, crash recovery and bounded resource soak. Retain verified original identities and package rollback evidence; do not use this workstation as the installer test target.

## 16. Screenshot and Live View Audit

Screenshots and streaming are separate capabilities.

| Layer | Existing implementation | Missing/limit |
| --- | --- | --- |
| Capture | Pure `capture_decision` eligibility helper (`endpoint_foundations.py:143`) | Explicitly says capture is not implemented; no scheduled collector/interval delivery |
| Import | Super Admin plus fresh MFA/import gate; validated/re-encoded image, event ID and assignment-at-capture; `foundation_router.py:701` | Authorized operator import, not agent upload |
| Storage | `PrivateScreenshot` encrypted binary in PostgreSQL, metadata/hash and expiry; `models.py:106` | Not an object-storage delivery pipeline; capacity/backup consequences unmeasured |
| Browse/content | Scoped filtering, grants bound to user/session/module/object, expiry and no-store response; `foundation.py:110`, `foundation_router.py:792` | Grant issuance is audited; per-image access completeness needs review/testing |
| Delete/retention | Soft content clearing and bounded manual expiry cleanup; `foundation_router.py:829,1021` | No automatic job, backup erasure or physical-media deletion guarantee |
| Live controls | Device/assignment/request/session records, operator approval, denial, end and expiry | State model has no operational streaming state; endpoint consent and start deliberately unavailable |

`/live-view/sessions/{id}/consent` rejects positive viewer-supplied consent (`foundation_router.py:979`); `/start` rejects streaming (`1013`). Operator approval is not endpoint consent. No WebRTC/video/signaling/TURN pipeline was found. Periodic screenshots must never be marketed as real-time video.

Future streaming needs short-lived device/session-bound authorization, a real endpoint consent channel, approved capture policy, authenticated signaling, WebRTC or another reviewed transport, ICE/STUN/TURN where required, bandwidth/session caps, revoke/lock/disconnect/expiry stop controls and session auditing. Keep a visible monitoring indicator and prevent capture of locked/secure desktops. This is post-pilot scope unless separately staffed and validated.

## 17. Application and URL Monitoring

Current ingestion supports normalized application identities and **domains only**. `foundation_schemas.py:83–140` rejects application paths and URL path/query/credential content; domain normalization is deliberate data minimization. Product labels saying Apps & URLs must not imply full browsing history collection.

| Requirement | Assessment |
| --- | --- |
| Foreground app/process detection | MISSING operational collector; a UsageObservation table is not detection |
| Duration/attribution | Imported intervals and pure union/overlap accounting exist; missing/conflicting coverage is unknown |
| Classification | Department override -> organization default -> neutral (`productivity/service.py:137`) |
| Browser/website visibility | No browser integration/extension or endpoint URL source found |
| App/URL blocking | Policy values/configuration exist; no proven enforcement or blocked-event collection |
| Violation alerts/notification | Alert lifecycle and SMTP test foundations exist; no end-to-end automatic blocked-app/domain alert delivery |
| Offline synchronization | No durable delivery queue or acknowledgement protocol |

Foreground process names identify a browser, not its current domain, tabs or complete history. If domain collection is approved, design a transparent supported browser extension/integration with explicit scope, identity binding, minimization and opt-in company policy. Do not scrape undocumented browser storage, intercept credentials/TLS or claim comprehensive URL visibility from process monitoring.

## 18. Device Management and Authorized Uninstall

Assignment and connectivity are independent. Assignment history persists; unassigned devices are root-scoped where appropriate. All eight views exist, but the broad Offline view includes all non-online rows (D04). `observed_connection_status()` at `devices/service.py:369` classifies no timestamp as never_connected, age up to threshold as online, the next threshold window as stale, then offline; timestamps too far in the future are stale. The default threshold is 300 seconds, configurable in `core/config.py`. Actual effective values are NOT VERIFIED. Do not silently substitute device uptime or attendance for these statuses.

Authorized uninstall already has useful foundations:

```text
Fresh-MFA Super Admin -> employee/device-bound grant -> hashed server record
-> five-minute code -> device-authenticated redemption -> used timestamp/audit
-> CLI service removal -> local credential/state cleanup
```

Sources: `devices/router.py:1147,329`, `devices/service.py:114,149`, `agent/uninstall.py:15,53`, `agent/__main__.py:96`. Grants bind to device and current credential hash, support revocation and one-use redemption, and never use a permanent master code. Tests cover rejection, identity preservation after failed removal and replay/expiry. PostgreSQL concurrent redemption and real uninstall were not verified.

| Removal path | Actual boundary |
| --- | --- |
| Authorized CLI | Redeems the code before service/local-state changes |
| Settings/msiexec/silent MSI | WiX removes service/binary without this online grant; no enforced equivalent workflow demonstrated |
| MSI repair/upgrade | No acceptance evidence; retained state and service recreation must be rehearsed |
| Backend deregistration | No complete pending-removal -> confirmed cleanup -> credential revocation/tombstone protocol found |
| Administrator stop/disable | OS administration remains possible; no comprehensive tamper protection established |
| Offline recovery | No approved offline administrative recovery package/process established |

Propose an auditable removal state machine with expiring authorization, durable pending-removal state, local cleanup result/installer reconciliation and final credential revocation. Treat a grant consumed before local failure as a recoverable interrupted operation, not completed uninstall. Keep normal Windows administrative recovery possible. Code gating is not tamper protection and must not become covert persistence or administrator lockout.

## 19. Backend and API Audit

`main.py:25–87` mounts modular routers under `/api/v1`. Static parsing found 154 literal route decorators in router files plus the health route: **155 declarations**, including aliases, disabled endpoints and optional capabilities. This is not a count of working features or an OpenAPI runtime verification.

| Domain | Declarations | Relevant entry points/source |
| --- | ---: | --- |
| Authentication | 30 | `auth/router.py:173–570`: bootstrap, login, challenges, sessions, TOTP, profile/password |
| WebAuthn | 8 | `auth/webauthn_router.py:68–153`: proof, registration, password-first assertion |
| Administration | 16 | `admin/router.py:220–900`: users, roles, scopes, recovery, audit |
| Departments | 7 | `departments/router.py:48–252`: directory, dependencies, CRUD |
| Employees/devices/agent | 26 | `devices/router.py:230–1229`: directories, assignments, enrollment, heartbeat, uninstall |
| Governance | 11 | `governance/router.py:55–645`: reports/PDF, roles, audit, alerts |
| Monitoring foundation | 27 | `monitoring/foundation_router.py:78–1021`: capabilities, manual attendance, imports, private reads, Live View controls, retention |
| Legacy monitoring facade | 3 | `monitoring/router.py:27,78,170`: employee timeline, summary, usage |
| Policies/productivity | 5 + 5 | Configuration, classification and rules |
| Settings | 13 | Public organization and authorized organization/notification/privacy/security APIs |
| Artifact/search/health | 2 + 1 + 1 | Published artifact downloads, scoped search, liveness |

Input validation uses Pydantic and constrained schemas; queries primarily use SQLAlchemy-bound expressions. Sensitive operations use server dependencies; frontend hiding is not authorization. Error handling sanitizes validation/connection output; CORS is explicit, not wildcard by default. No SQL-injection exploit was confirmed. No penetration/network scan was performed.

Potential maintenance duplication: `/devices` versus `/devices/directory`, `/employees` versus `/employees/directory`, admin/governance role and audit surfaces, legacy versus additive monitoring APIs, and duplicated date/category representations. These are not automatically unused or abandoned: legacy paths remain consumed by caches/clients. Map consumers and response contracts before deprecation. Literal-string scans cannot prove all dynamic frontend requests are correct; earlier tests provide bounded support, and browser/API contract tracing remains proposed.

`/health` returns static liveness (`domains/health.py:6`), not database/storage readiness. A successful health request alone cannot prove a functional workforce application. Global readiness, worker status, trusted proxy/security-header configuration and production observability are not established. Jenkins contains remote transfer stages despite older README statements implying no deployment workflow; never execute the pipeline during audit.

## 20. Database and Data Integrity

Source migration ancestry, independently read as literals without executing migrations:

```text
d1192f926481 -> 7c4f8d9a21b3 -> a831e2d64f09 -> b62c1f0e947a
-> f1c4d9e7a201 -> 3e71c9d2a6b4 -> c82b4e916fa0 -> e53a7f4b2c19
-> 9a4e2c7d1b60 -> 4b7e91a0c2d3 -> c7f31a9b2e60 -> e6b4a92f7c31
```

One base/head, no broken parent link found. The actual database revision and applied constraints are NOT VERIFIED. Startup tooling requires the current employee-agent authorization head when present (`scripts/check_db_revision.py:12,35`). Backup allowlists still stop at older revisions (D03). Migrations add schema; normal startup does not run them.

| Data area | Existing protection | Gap/qualification |
| --- | --- | --- |
| Identity | Unique employee code, device UID, usernames/credential hashes | Organization ownership is single-deployment context; no tenant FK boundary |
| Assignment | Partial unique active-device index, close timestamps and department snapshot | No complete interval-exclusion constraint for arbitrary overlapping historical assignments |
| Attendance | Unique employee/work_date, revision and ordered timestamps | One daily row cannot represent a multi-block roster/approval engine |
| Observation | Unique device/event ID, kind/source constraints, event-time assignment | No operational agent event sequence/acknowledgement path |
| Media | Device/event ID uniqueness, positive bounded size, encrypted content | Stored in DB; volume/retention/restore unqualified |
| Enrollment | Row locks, expiry, counts/check constraints and hashed secrets | Intended multi-use employee token conflicts with one-time requirement; SQLite cannot prove PostgreSQL lock behavior |
| Transactions | Enrollment/device/assignment changes committed together; optimistic correction plus row locks | Deadlocks, retries and actual concurrent PostgreSQL outcomes need tests |
| Audit | Actor, action, target, timestamp, redacted metadata and scope stamp | Application-managed records are not immutable audit storage |

Monitoring history stores event-time employee/department/assignment identifiers. Reassignment must not rewrite that history. Legacy ActivityEvent/ApplicationUsage/DomainUsage/UsbEvent/ScreenshotMetadata/AttendanceRecord coexist with newer monitoring tables; new reads intentionally avoid silently backfilling unreviewed legacy data (`foundation.py`, `foundation_router.py:321`). This is a migration/provenance boundary, not proof that every legacy model is dead code. Keep constraints and safe rollback/recovery designs together.

## 21. Security and Privacy Assessment

No Critical exploitable vulnerability was demonstrated. High-priority release gaps are not a declaration of compromise. D01–D03 and R01–R03 require resolution or explicit acceptance before an endpoint/monitoring production release.

| Boundary | Positive evidence | Remaining risk |
| --- | --- | --- |
| Authentication/MFA | Password hashing, pending-state separation, TOTP replay consumption, recovery/session revocation | Production absolute cap and distributed abuse controls; real passkey rollout unknown |
| Authorization | Explicit permissions/department scope; Super Admin guards on USB/security operations | No multi-tenant guarantees; shared-device/session authorization incomplete |
| Browser | Cookie/Origin/custom-header protections; React escaping; no dangerous HTML injection found in searched components | Browser CSP/header deployment, contrast/accessibility and actual CORS/proxy behavior unknown |
| Agent | HTTPS rules, credential hashes, DPAPI and ACL checks | Installed service account, per-service isolation, recovery, rotation and signing unqualified |
| Private media | Encrypted storage, validated imports, scoped expiring access and no-store | Actual capture consent, access-audit completeness, key rotation and retention jobs incomplete |
| Secrets/logs | Environment files ignored, audit/log redaction helpers | No comprehensive historical secret scan; inaccessible private config; free-text redaction is not a full guarantee |
| Privacy | Collection unavailable/default-off foundations and honest disclosures | Company authorization, employee notices, business retention, access reviews and deletion governance need approval |
| Dependencies | npm lockfile, explicit manifests | Python ranges/no lock; no complete current vulnerability scan |

The installed/locked `source-map-js` 1.2.1 matches the affected range of the High advisory [GHSA-68fv-2mgg-jv7q](https://github.com/advisories/GHSA-68fv-2mgg-jv7q), which identifies 1.2.2 as patched. This advisory was verified earlier in the conversation; its refresh timed out during this audit. Application exploitability was not established. The earlier `braces` advisory [GHSA-vfj7-8cjw-p6xm](https://github.com/advisories/GHSA-vfj7-8cjw-p6xm) was withdrawn and must not be counted as an active High finding. No packages were changed or external security scan run.

Saved privacy switches are configuration values (`settings/router.py:429`); they do not enforce collection or drive actual import expiry, which uses separate settings (`foundation.py:324`, `foundation_router.py:712`). The UI discloses this. Read expiry and bounded manual purging exist, but automated deletion, heartbeat/session/audit retention and backup-retention ownership are incomplete. Clearing ciphertext is not a promise of physical deletion from database pages, replicas or backups.

For India deployment, obtain an appropriately qualified review of notices, employment policy, access/purpose limits, retention and applicable obligations before monitoring activation. This audit makes no legal-compliance certification and collected no employee screenshots/history or personal records.

## 22. Commercial SaaS Readiness

| Requirement | Current state | Timing recommendation |
| --- | --- | --- |
| Tenant/customer ownership | MISSING; OrganizationProfile is not tenant isolation | Decide architecture after single-company pilot; do not host unrelated customers in this unscoped schema |
| Customer administration | Current users/roles administer one deployment | Separate customer/platform authority before commercial multi-tenancy |
| Employee/device licensing | No license model/enforcement | Defer; five-device enrollment allowance is not licensing |
| Plans/entitlements/subscriptions | No implementation found | Defer billing/renewal workflows beyond December |
| Expiry/renewal/offline behavior | No signed license/offline-grace protocol | Design commercial policy explicitly; never disable OS recovery or silently destroy data |
| Storage/audit/job isolation | Department scope only | Tenant-aware keys, queries, jobs, logs, backups and exports needed |
| Support impersonation | No formal scoped support-access product found | Do not add a Super Admin bypass as a shortcut |
| Deployment model | Local development and test-transfer pipeline | Qualify one-company deployment first; external hosting NOT VERIFIED |

The stack can evolve into a commercial product; the current ownership model cannot simply be branded multi-tenant. An isolated deployment per customer is a possible later commercial model, but still needs licensing, upgrades, support boundaries, retention and recovery. A shared-schema model requires end-to-end ownership design, constraints, query enforcement and negative isolation tests. Neither should displace the immediate pilot.

## 23. Performance and Scalability

**No throughput, latency, CPU/RAM or storage benchmark was run.** Estimates below are arithmetic planning assumptions, not measured capacity or an approved schedule.

At a 60-second heartbeat, assuming continuous operation and one stored heartbeat per accepted request:

| Devices | Average requests/second | Heartbeat rows/day |
| ---: | ---: | ---: |
| 5 | 0.083 | 7,200 |
| 20 | 0.333 | 28,800 |
| 50 | 0.833 | 72,000 |
| 250 | 4.167 | 360,000 |

At 15 seconds, multiply by four: 250 devices produce approximately 1.44 million heartbeat rows/day. Defaults and constraints appear in `apps/agent/src/lingaasys_agent/config.py:14` and API `core/config.py`; actual effective interval is NOT VERIFIED. Agent payload reports metadata, not screenshot bytes. Retention/rollup is essential even for modest write rates; indexes, WAL, backups, autovacuum and query patterns matter more than average request count alone.

Illustrative future screenshot budget: 250 devices × 8 approved hours/day × 12 images/hour = 24,000 images/day. At an assumed 200 KB/image, that is 4.8 GB/day or 33.6 GB over seven days before metadata/WAL/replicas/backups. Neither the interval nor size is an implemented default. Imported PNG output can differ substantially. Ten concurrent 2 Mbit/s live streams would require about 20 Mbit/s aggregate media before relay/copy overhead; no current streaming capacity exists.

Static hotspots: latest heartbeat query per serialized device (`devices/router.py:86,112`), unbounded legacy lists (`repository.py:16,75`), multiple summary counts, 30-second visible dashboard refresh (`Dashboard.tsx:25`), media stored in PostgreSQL, in-memory rate-limit dictionaries and growing heartbeat/auth/audit tables without operational retention. Artifact downloads read the entire file into memory (`agent_artifacts/router.py:40`); later large packages need bounded streaming.

Acceptance progression: 1–5 authorized lab devices -> 10–20 pilot -> 50 department pilot -> representative synthetic 250-device load and real staged acceptance -> future growth. At each gate measure p50/p95 API/query latency, database rows/bytes/WAL, queue lag, duplicates/gaps, disk/backup restore time, agent CPU/RSS, outage recovery and concurrent console users. Agree budgets before tests; no 250+ device production capacity is established by this report.

## 24. Existing Test Coverage

Source inventory (functions/methods before parameter expansion):

| Suite | Files | Declared tests | Evidence type |
| --- | ---: | ---: | --- |
| `apps/api/tests` | 32 | 338 | In-process ASGI, in-memory SQLite, RBAC/auth/organization/monitoring/security and source contracts |
| `apps/agent/tests` | 9 | 79 | Protocol, identity, fake transport, service mocks, current-user DPAPI and packaging-source checks |
| `scripts/tests` | 5 | 27 | Offline schema/backup guard/runner tests |
| `apps/api/tests_postgres` | 4 | 19 | Separate guarded PostgreSQL migrations/MFA concurrency/scope suites; NOT RUN here |
| `apps/api/tests_windows_postgres` | 4 | 18 | Separate PostgreSQL/Windows fixture suites; NOT RUN here |
| `apps/web/tests/*.test.mjs` | 18 | 147 earlier executed cases | Node helper/synthetic component/API contracts; not equivalent to browser E2E |

Earlier Phase 1 execution, retained in `docs/phase1-test-baseline-results.md` and its external evidence directory:

| Command/result | Prior executed outcome; not repeated in this audit |
| --- | --- |
| `npm.cmd run check:baseline` | Exit 0: typecheck, ESLint, 147 frontend tests and 700 combined API/agent/tooling Python cases passed |
| Focused entrypoint/frontend/schema/runner | 34 passed |
| Service-foundation/service-v1/entrypoint ordering | 51 passed |
| Final authorized-uninstall/entrypoint pair | 22 passed |
| Tooling | 46 passed |
| Ruff/targeted format/Prettier/Git whitespace | Passed; no global format certification |
| Full Python warnings | 14 existing deprecation warnings; not failures |

The SQLite fixture clears deployment environment, disables dotenv and rejects non-memory database connections (`tests/conftest.py:23–43`). It also replaces normal threadpool execution, so it does not establish real database concurrency or production threading. Agent routing fakes stay scoped and restore module/package state; tests now cannot reach native service control through that harness. Packaging tests inspect source; current-user DPAPI is not LocalService proof. Existing `verify_*.py` browser/live scripts were not executed or treated as proof.

This audit executed only file/Git inventory, hashing, AST parsing, UTF-8 scans, dependency metadata reading, artifact file enumeration and documentation lookup. It did not run pytest/npm checks, health requests, database queries, installers or unknown verification scripts. An attempted read of `.env` was denied and marked NOT VERIFIED. Shell query syntax was corrected where needed; these read-only inspection errors are not application failures.

Proposed tests requiring approval:

| Test group | Exact scope/environment | Acceptance evidence |
| --- | --- | --- |
| Authentication | Disposable HTTPS fixture account; optional vs required MFA, recovery, physical passkey registration/assertion/revocation | Mandatory disable denied; optional disable verified; replay/origin errors rejected; sessions revoked appropriately |
| Database | Guarded disposable PostgreSQL instance, reviewed migrations and concurrent token/assignment/correction tests | One-use redemption, atomic failures, retained identity/history, no shared DB connections |
| Recovery | Current-head backup restored into a separate disposable database | Schema, counts, ownership, constraints and representative application behavior match |
| Windows lifecycle | Clean VM snapshot, approved signed MSI, synthetic device | Fresh install/upgrade/repair/reboot/start-before-network/crash/offline/reconnect/uninstall/rollback and LocalService DPAPI |
| Workforce accuracy | Synthetic session/assignment/sleep/gap/overnight fixtures and approved schedules | No duplicate time; unknown remains unknown; correction approvals and audit are reproducible |
| Monitoring | Authorized session helper and fixture API/storage only | App/domain scope, screenshot policy/upload/expiry, queue replay and USB identity verified independently |
| Live sessions | Later lab with consent/signaling/relay | Authorized endpoint start/stop/lock/expiry/revoke, bandwidth and audit; no screenshot-as-video claim |
| UI/typography | Anonymized fixtures, three browsers and scaling/zoom/keyboard matrix | Readable text, correct font/spacing, no clipping, accessible interactions |
| Scale | Synthetic 5/20/50/250-device traffic without production targets | Measured budgets and storage/queue/recovery behavior, not extrapolation alone |

No command authorizing these future runtime operations is implied by creating this report.

## 25. Defect Register

Priorities: P0 security/data/release prerequisite; P1 core workflow; P2 important maintenance; P3 visual polish. Severity measures impact; priority includes release sequencing. A P0 gate does not mean a Critical exploit was proven. Effort is an engineering-day planning estimate including focused verification, excluding procurement/approvals. Do not sum all rows as a fixed bid; some overlap.

### Source-confirmed defects/contracts (six counted)

| ID | Module; problem and user impact | Priority / severity | Evidence, verified cause and solution |
| --- | --- | --- | --- |
| D01 | Enrollment: one employee authorization can enroll multiple devices; violates required one-time control | P0 / High | `devices/service.py:89,172,276`, `test_employee_agent_security.py:26`: max_uses is remaining allowance, not one. Issue one-use authorizations per endpoint while retaining multiple-device ownership. PostgreSQL race failure is not assumed. |
| D02 | Sessions: active production session has no separate absolute deadline | P0 / High | `auth/service.py:181–209`: cap is gated to specific Windows development environment. Approve a production maximum and enforce it from immutable login time, preserving idle/revocation/fresh-MFA checks. |
| D03 | Recovery: guarded backup/restore cannot accept current source schema | P0 / High | `backup_local_database.py:24–27,120,438` excludes head required by `check_db_revision.py:12`. Extend reviewed current-head recovery validation; do not just widen an allowlist. |
| D04 | Device categories: Offline includes missing heartbeats/stale while row status says otherwise | P1 / Medium | `devices/directory.py:138` versus `service.py:369`; frontend mirrors broad grouping. Approve a single authoritative category contract and expose unknown/never-connected distinctly. |
| D05 | Dates: browser-local/UTC displays and UTC date-only filters do not meet required IST user day | P1 / Medium | `Dashboard.tsx:164`, `Devices.tsx:461`, `monitoring.ts:84`, `AttendanceEditor.tsx:33`, `foundation.py:144`, `governance/pdf.py:83`. Reuse IST formatter; add approved interval semantics instead of relabelling UTC dates. |
| D06 | Identity: deprecated EC still appears in device/search UI | P2 / Low | `DeviceDetailsDrawer.tsx:247`, `GlobalSearch.tsx:67`. Remove display remnants and use Employee ID; do not drop historical columns without migration approval. |

| ID | Dependencies and estimated effort | Proposed validation procedure (not run) |
| --- | --- | --- |
| D01 | Approved enrollment contract, disposable PostgreSQL; 2–4 days | Concurrent same-token attempts yield one success; expiry/revoke/rollback/device collision and multiple separate employee tokens behave correctly. |
| D02 | Approved session/security policy; 2–3 days | Boundary time, active multi-tab/polling, factor replacement, restart, role-policy change and revocation tests cannot extend the cap. |
| D03 | Approved disposable DB and protected backup storage; 2–3 days | Restore current-head backup into a separate instance; compare schema/constraints/ownership/counts and representative auth/assignment behavior. |
| D04 | Product definition and API/client coordination; 1–2 days | Null/future/boundary/stale/offline cases agree between rows, counts, dashboard and all eight filters. |
| D05 | Approved interval contract and export specification; 2–4 days | 18:30 UTC previous-day start for IST day, midnight/overnight/date-only/invalid timestamps and browser-timezone independence across UI/export. |
| D06 | Confirm Employee ID-only display; 0.5–1 day | Search/detail/assignment/profile renders never expose EC as a primary/display field; PATCH omits retained legacy value. |

### Risks, partial implementations and reported issues (not added to defect count)

| ID | Module; problem and impact | Priority / severity | Evidence and cause status; recommended response |
| --- | --- | --- | --- |
| R01 | Windows distribution/service: endpoint reliability/publisher trust unqualified | P0 / High | EXE/WiX sources exist; installed service, signing and lifecycle NOT VERIFIED. Qualify signed package, account access, ACLs and recovery in VM. |
| R02 | Monitoring: collection/queue/session attribution absent | P0 for monitoring launch / High | `metadata.py:48`, pure endpoint helpers and operator-import APIs. Missing integration, not a broken operational collector. Implement one authorized pipeline at a time after identity/delivery contracts. |
| R03 | Privacy/retention: policy settings and bounded manual expiry are not an operating retention service | P0 before monitoring / High | `settings/router.py:429`, `foundation.py:324`, `foundation_router.py:1021`. Confirm governance/key/backup policy and implement auditable scheduled lifecycle. |
| R04 | Abuse controls: process-local dictionaries do not establish distributed rate limiting; unique keys can accumulate | P1 / Medium | `auth/router.py:61,195`; device rate-limit dictionaries. Confirm deployment topology and use bounded shared controls; no DoS was attempted. |
| R05 | Capacity: unbounded legacy lists, per-row metadata queries and growing tables | P1 before 250 devices / Medium | `devices/router.py:86,112`, `repository.py:16,75`, `AgentHeartbeat`. Query/load/retention review needed; overload not measured. |
| R06 | Dependency/build reproducibility and production headers | P1 / Medium, advisory root High | Python ranges/no lock, affected source-map-js lock entry; production proxy unknown. Scoped dependency review, reproducible builds and deployed-header checks after approval. |
| R07 | Reported passkey failure | P1 / High for affected users | `webauthn_service.py:44`, `webauthn_router.py:20`, `webauthn.ts:22`; effective config/physical ceremony NOT VERIFIED. Diagnose gates first; preserve HTTPS/RP/user verification. |
| R08 | Reported inability to disable authenticator | P2 / Low unless optional-user failure reproduced | `Settings.tsx:674`, `auth/service.py:709`. Mandatory policy is confirmed; user's policy/error NOT VERIFIED. Explain replacement/recovery versus optional disable; do not weaken required MFA. |
| R09 | Reported blur/misalignment | P3 / Low pending evidence | `styles.css:12,51,181`, `product.css:55`, `enterprise.css:25–58`; CSS risks are static, actual rendering NOT VERIFIED. SCREENSHOT OR BROWSER TEST REQUIRED. |
| R10 | Uninstall: CLI grant does not govern MSI and cleanup/deregistration are incomplete | P1 / High | WiX `ServiceControl Remove=uninstall`; `uninstall.py:53`; grant consumption only marks use. Design recoverable removal/receipt/credential revocation without blocking legitimate OS administration. |
| R11 | Commercial isolation/licensing absent | P0 before shared-customer hosting / High | No tenant FKs/license model; `foundation.py:74` rejects tenant selectors. Do not claim a current tenant leak: multi-tenant deployment is unsupported. Decide isolation before implementation. |
| R12 | Duplicate/legacy APIs and inconsistent product copy | P2 / Medium | Legacy/directory/admin/governance variants; `navigation.ts:48,56` implies capabilities beyond implemented scope. Map consumers; consolidate deliberately and correct misleading descriptions. |
| R13 | Operational readiness | P1 / Medium | Static `/health`, no reviewed production proxy/worker monitoring or current-schema disaster-recovery acceptance. Establish separate readiness, operational telemetry and rollback/runbooks. |

| ID | Dependencies and estimated effort | Proposed validation procedure (not run) |
| --- | --- | --- |
| R01 | Windows VM/snapshot, certificate, toolchain, D01/D03; 8–12 days initially, uncertainty high | Install/repair/reboot/crash/outage/upgrade/downgrade/uninstall/rollback, LocalService DPAPI and resource soak. |
| R02 | Approved monitoring policy, session helper, queue/ingestion schema; 15–30+ days for a first reliable activity/app slice | Synthetic and VM lock/switch/sleep/gap/offline/replay/reassignment tests; prove coverage and no double counting. |
| R03 | Retention/legal/business ownership, worker and restore design; 3–6 days plus review | Expiry cannot expose data; bounded retries/purge/backups/holds are auditable and access remains denied after revocation. |
| R04 | Worker topology/shared state decision; 2–4 days | Multi-worker/restart and bounded-key abuse tests on fixtures, with legitimate login/retry behavior preserved. |
| R05 | Representative data/load environment; 3–5 days for initial profiling | Query counts/plans, 5/20/50/250 synthetic rates, concurrent dashboards, growth and backup recovery measurements. |
| R06 | Dependency/publisher approval and production topology; 2–4 days initially | Resolve/scan dependency tree, repeat tests/build on approved host, inspect actual TLS/CORS/CSP/headers; no audit fix-force. |
| R07 | Sanitized config access, HTTPS fixture, hardware authenticator; 1–3 diagnostic days | Section 11 physical registration/assertion/replay/origin/recovery matrix; retain exact sanitized failure codes. |
| R08 | Affected role/MFA requirement; 0.5–1 diagnostic day | Optional vs mandatory fixture cases; fresh-factor requirement, used TOTP, recovery and re-enrollment remain enforced. |
| R09 | Authorized fixture browser/scaling matrix; 1–2 diagnostic days, fixes sized afterward | Compare computed font/box/transform/DPR/zoom and keyboard/dark layouts; no claim of fix before visuals. |
| R10 | Approved lifecycle/installer policy, signed package, D03; 3–5 days beyond basic CLI | Concurrent/expired/replayed grant, failed local removal, MSI/silent/repair/upgrade and final server state/credential checks. |
| R11 | Commercial deployment/ownership decision; separate discovery estimate | Cross-customer negative tests for every query/export/media/job/audit plus licensing expiry/renewal; not December pilot scope. |
| R12 | Client/API inventory; 1–3 days for mapping/copy only | Existing client flows keep working; stale endpoint removal requires compatibility tests and deprecation plan. |
| R13 | Hosting/storage/worker ownership and current-schema recovery; 2–4 days initially | Dependency failure yields non-ready status; monitoring/restore/release rollback drills in approved lab. |

## 26. Architecture and Dependency Gaps

```text
approved policies + schema/recovery confidence
    -> secure enrollment + credential/session lifecycle
    -> qualified Windows service and signed distribution
    -> verified per-user identity/session component
    -> bounded durable event queue + authenticated versioned ingestion
    -> event-time assignment + deduplication + gap reconciliation
    -> activity/attendance/usage/private-media views
    -> scheduled policies/alerts/retention + bounded reports
    -> operational acceptance and staged rollout
```

Missing links cannot be supplied by frontend tabs. In particular, the heartbeat protocol does not carry application events; `endpoint_foundations.py` is pure accounting/policy evaluation, not a connected runtime; operator screenshots are not a capture/upload pipeline; stored Live View approvals are not streaming; saved privacy switches are not runtime enforcement; artifact download is not secure auto-update.

Reuse the existing auth/session/generation machinery, scope checks, identities, assignment history, validation/import semantics and UI components. Redesign or extend the telemetry/session/delivery boundary, coordinated time/category contracts, current-schema recovery and installer lifecycle. Keep operational jobs separate from request handling. Introduce durable background infrastructure only with a measured requirement and clear ownership; no unnecessary framework replacement is justified.

Potentially obsolete code requires consumer mapping: old monitoring tables/APIs, disabled email OTP code paths, cache-local policy identifiers and older report documents coexist with current implementations. `@types/qrcode` is in runtime dependencies; moving type-only dependencies is low-priority manifest hygiene, not a release rescue. No dependency was removed based solely on search results. No Git history rewrite or old V1 foundation is proposed.

## 27. Prioritized Development Backlog

| Tier | Work | Release disposition |
| --- | --- | --- |
| Must-have | Approve one-time enrollment/session policy; current-schema recovery; independent identity/scope; stable category/time contract | Required before production pilot acceptance |
| Must-have | Signed, visible Windows service package; LocalService ACL/DPAPI and outage/reboot/removal qualification | Required before managed endpoint distribution; unsigned EXE remains lab-only |
| Must-have | Accurate capability/provenance disclosures; manual attendance corrections/audit if attendance is offered | No fabricated agent attendance or sample-as-live views |
| Must-have | Supported recovery, rate limits, retention ownership, operational readiness and fixture/DB/VM tests | Pilot scope and risk acceptance must be explicit |
| Should-have | Passkey rollout qualification, visual accessibility/typography fixes, pagination/query tuning | Include only if diagnostics and capacity permit; keep TOTP fallback/recovery supported |
| Should-have | Clear operational reports, device-status alert evaluation, consistent IST exports | Scope to implemented data sources |
| Future enhancement | Session-aware app/activity collectors, verified browser domains, policy screenshots/USB | Separate approved slices after reliable identity/queue/ingestion; not an automatic December promise |
| Future enhancement | True live video, secure auto-update fleet orchestration, shared-device multi-session reconciliation | Dedicated designs, environments and field acceptance |
| Future enhancement | Tenant/licensing/subscription/customer support plane | After one-company product validation |
| Unnecessary immediate complexity | Go rewrite, second UI framework, decorative 3D redesign, EDR-equivalence claims or billing before reliable endpoint management | Defer; no demonstrated need |

Feature-level comparison is against the stated workforce/monitoring requirements and common workflow categories, not a claimed inspection of We360 or another proprietary platform. No external branding/source/assets were copied.

## 28. November 10–December 10 Roadmap

There are **30 calendar days** between 10 November and 10 December, with **22 Monday–Friday workdays from 11 November through 10 December**, before company holidays/leave. The audit/test-baseline work already completed on 10 November is not scheduled again. Staffing and procurement availability are unknown.

**Proposed pilot scope:** one company, 10–20 approved Windows devices, organization/employee/device workflows, authenticated inventory/heartbeat, verified service lifecycle, scoped operational reporting and clearly identified manual attendance. Passkeys only after physical acceptance; TOTP remains supported. No claim of operational surveillance, streaming, automatic app/URL blocking, commercial multi-tenancy or 250-device readiness.

| Window (2026) | Workstream / engineering-day estimate | Dependencies and acceptance gate |
| --- | --- | --- |
| 10 Nov | Audit complete; developer decisions/environment allocation | Confirm pilot scope, owners, exact MFA policy, current-schema recovery approval and certificate/VM access |
| 11–17 Nov | R1: security/enrollment contracts and recovery, 6–10 engineer-days | Disposable PostgreSQL only; reviewed restore proof, one-use redemption tests and approved session/rate-limit plan; do not weaken mandatory MFA |
| 18–20 Nov | R2: employee/device/manual-attendance consistency, 4–6 engineer-days | R1 contracts stable; resolve category/identity/time blockers and manual correction/export acceptance; scope-cut if interval contract exceeds window |
| 11–27 Nov, parallel with R1/R2 | R3: Windows package/service qualification, 8–12 engineer-days | Signing/VM access from outset; finish final protocol-dependent cases after R1; signed install/reboot/outage/repair/removal evidence by 27 Nov |
| 30 Nov–4 Dec | R4: controlled 10–20-device management pilot, 3–5 engineer-days | Only after R1–R3 gates; measure heartbeat continuity, resource use, identity retention, support/recovery and scoped reports |
| 7–10 Dec | R5: regressions, restore/rollback drill and go/no-go, 4–6 engineer-days | No unresolved release-blocking gaps; complete evidence pack, support owner, rollback procedure and explicit authorization |

Planning envelope: **25–39 engineer-days**, with overlapping work and QA support, not a guaranteed delivery estimate. Two full-time engineers provide about 44 engineer-days before leave; external lead times can consume the apparent buffer. One engineer has about 22 workdays and should target an administration/lab beta rather than promise the complete installed-device pilot. These estimates must be refined after diagnostics and access are approved.

Critical path: approved scope/policies and disposable recovery -> finalized enrollment/session contract -> final signed package/LocalService acceptance -> pilot soak -> restore/rollback/release review. Certificate procurement, clean Windows VM access, physical authenticator availability and database test isolation are external blockers. UI diagnostics/copy/accessibility review and Windows package preparation can proceed in parallel once authorized, but simultaneous unrelated product implementations are not required.

Decision points: no signer/VM or failed credential access means no endpoint distribution; no approved recovery means no schema rollout; no trustworthy telemetry means no automated attendance claim; failed pilot means remain a lab candidate. Reserve at least the pilot/release window rather than consume it with new features.

Defer beyond 10 December: true Live View, comprehensive browser URLs, multi-session/shared-device attendance, automatic app/USB enforcement, fleet auto-update, full hardware/software inventory, commercial licensing/tenancy and large-scale claims. A reliable first activity/app slice alone is estimated at 15–30+ additional engineer-days with major uncertainty; complete monitoring is larger. A full commercial monitoring product by the target is **not substantiated**.

## 29. Recommended Implementation Sequence

1. Approve scope and establish current-schema backup/restore verification on a disposable instance. Preserve the passing Phase 1 baseline.
2. Reconcile one-use endpoint authorization, production session lifetime and bounded/shared abuse controls; obtain approval for contracts/policy before changes.
3. Finish organization/device/time semantics and narrow manual-attendance workflows without collecting telemetry.
4. Qualify signed Windows service/installer in VM; validate supported recovery and transparent uninstall paths.
5. Run a controlled management pilot and operational recovery/release acceptance.
6. After separate approval, introduce one session-aware telemetry capability with durable delivery, provenance, scoped reads and retention.
7. Add attendance reconciliation/schedule approval, richer alerts/reports and later media/streaming only after upstream evidence is trustworthy.
8. Address commercial tenancy/licensing only after deployment and ownership architecture decisions.

This sequence extends, rather than repeats, the completed Phase 1 test repairs. Each implementation needs exact file review, verified timestamped external backups/hashes, focused changes/tests and review before the next phase. Database migrations, policy changes, endpoint installation and deployment require explicit approval.

## 30. Immediate Next Actions

**First recommended implementation task: restore trustworthy current-schema backup/restore verification (D03) in an explicitly approved disposable PostgreSQL environment.** The existing verifier rejects the schema required by current source. Resolve that recovery prerequisite before rolling out subsequent security/schema changes; prove a restored database rather than merely changing allowed revision strings.

Prepare for approval: target revision/fixture manifest, no-production/no-shared-DB guards, protected backup location, restore assertions, exact files (`scripts/backup_local_database.py`, recovery/schema tests and documentation), rollback procedure and acceptance evidence. This task is proposed only and was not started.

In parallel at the planning level, obtain the affected MFA account policy and sanitized error, intended HTTPS/RP origin, Windows VM/signing ownership and December scope. Runtime diagnostics in sections 10, 11 and 24 remain pending approval. Do not request passwords, factor secrets, private keys, employee browsing history or production screenshots.

## 31. Questions Requiring Developer Confirmation

1. Is the 10 December target an internal administration beta, installed-device pilot, or a general commercial monitoring release? Which capabilities are mandatory for sign-off?
2. How many engineers/QA staff and working days are available, including leave/holidays and Windows specialization?
3. What account type is affected by MFA disabling: Super Admin, mandatory-MFA account, or optional account? What sanitized error/status is shown?
4. Is WebAuthn rollout approved, and what is the intended HTTPS/RP deployment origin? Can sanitized flag/origin compatibility results be supplied without private config?
5. Can an isolated PostgreSQL fixture instance and clean Windows VM snapshots be approved? Who owns code signing and the certificate lead time?
6. Are departments deliberately flat? Are multiple simultaneous employees/sessions on one device required for the first release?
7. Are 09:30–18:30 and 13:30–14:30 authoritative schedules for every relevant employee? What are shift, holiday, weekly-off, grace, approval and overnight rules?
8. Which monitoring data is authorized, what employee notices are required, and who approves access, purpose, retention, legal holds and backup lifecycle?
9. Is the requested enrollment authorization strictly one endpoint per code? The current employee-bound implementation allows several uses and requires reconciliation.
10. What installer removal/recovery behavior is acceptable online/offline, and how should a removed endpoint be deregistered without obstructing OS administration?
11. Is commercial deployment expected to isolate customers by deployment/database, or use a reviewed multi-tenant service? What licensing requirements are actually needed after pilot?

These questions do not block the completed static report; they block dependent implementation or runtime tests. Silence is not approval.

## 32. Final Project Readiness Assessment

| Dimension | Assessment |
| --- | --- |
| Administration foundation | Substantial and reusable; earlier isolated tests pass |
| Workforce accuracy | Manual attendance usable in its limited contract; automatic attendance not operational |
| Monitoring | Operator-import/control-plane foundation; endpoint collectors/streaming missing |
| Security | Meaningful MFA/RBAC/credential controls; identified production contract/recovery gaps remain |
| Windows distribution | Reusable agent and EXE source/artifact; signed installer and installed lifecycle NOT VERIFIED |
| Data integrity | Constraints and event-time history exist; PostgreSQL concurrency/recovery need approval and proof |
| UI quality | Consistent foundations and known source risks; reported typography defects require browser evidence |
| Commercial readiness | No tenant/licensing layer; current system is single-organization |
| Scale/operations | No measured 250+ capacity, automated retention/release readiness or complete disaster-recovery qualification |
| Deadline | Conditional, narrowed 10–20-device management pilot only; full commercial monitoring not a supported promise |

Audit confidence: **High for the accessible static architecture and the explicit code paths cited; Medium for cross-layer behavior supported by earlier fixture tests; Low for current deployment, private configuration, physical authenticators, typography rendering, installed Windows lifecycle and production scale.** No numerical confidence percentage is assigned. Inaccessible configuration/infrastructure is NOT VERIFIED, not presumed broken or safe.

Evidence boundary: the latest completed baseline is Phase 1's 147 frontend/700 Python passing tests, not the earlier failing audit baseline. This audit did not rerun those commands or claim new runtime success. It inspected primary Windows/WebAuthn documentation and advisory information only; it did not scan external services or inspect competitors.

Safety: all 387 starting tracked/untracked file hashes were verified unchanged; this master report is the sole authorized new file. No application code, tests, migrations, dependencies, private configuration, real employee/device data, service/firewall/authentication settings or production infrastructure was modified. No package installation, build, database query/migration, service restart, commit, push, deployment or forbidden Git reset/clean/checkout/restore/stash/switch operation occurred.

Final preservation check: original HEAD retained; zero changed or missing starting files; exactly one added file, `docs/LINGAASYS360_MASTER_AUDIT_2026-11-10.md`; Git status is 98 modified tracked files and 141 untracked entries, versus the initial 98 and 140. All 32 required numbered sections and the 30-module ledger were checked statically. This is a report-structure/preservation check, not application runtime validation.

**STOP: implementation and runtime verification require the developer's next explicit instruction.**
