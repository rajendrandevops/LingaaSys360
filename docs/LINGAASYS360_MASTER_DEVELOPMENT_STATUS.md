# LingaaSys∞ V2 — Master development status and gated roadmap

Audit date: **29 November 2026, Asia/Kolkata**. Project: `C:\Users\Admin\Documents\LingaaSys360`.

**Decision: NOT PRODUCTION READY. Preserve and finish the existing implementation; do not restart it.** This is a source/Git audit with isolated API tests, not a deployment, browser visual acceptance, native installation or PostgreSQL certification. Creating this report is the only repository change authorized/performed by this audit.

Evidence directory: `C:\Users\Admin\AppData\Local\Temp\LingaaSys360-MasterAudit-20261129-130257`. All evidence names below resolve there unless a repository path is specified. Operational dotenv, enrolled Agent state/DPAPI material, employee data and remote systems were not read. No compiler, image build, migration, installer, reboot, service control, remote fetch/push or infrastructure operation was run. Historical reports are explicitly separated from current findings.

## 1. Executive summary

The project has a substantial React administration application, a FastAPI/SQLAlchemy backend, password-first MFA, device enrollment/heartbeat, scoped directories/reporting, a Windows service implementation, and deliberately disabled installer/telemetry foundations. These are actual source components, not a missing application. They do **not** constitute an operational employee monitoring product or a production Setup EXE.

| Area | Present source | Current evidence | Release assessment |
| --- | --- | --- | --- |
| Web administration | 20 primary page IDs, directory/detail variants, auth states | Route/component/client inspection; no fresh browser render | Substantial integration; current visual/device acceptance unverified |
| API and persistence | 161 decorated endpoint declarations, 54 declared ORM tables, 15 migration files | Current guarded API suite; explicit schema probes | Synthetic API behavior verified within test scope; deployed PG behavior unverified |
| Authentication | Password, TOTP, recovery, password-first WebAuthn | Current source and synthetic cryptographic tests | TOTP implemented; WebAuthn rollout and later-schema compatibility block release |
| Windows Agent | Persistent UID/UUID, DPAPI, HTTPS enrollment/heartbeat, service/backoff/locking | Source review; prior isolated/native-primitive tests are historical | Installed LocalService/boot/TLS proof absent |
| Setup/MSI | Coordinator, providers, C# trust/IPC, native CA source, durable lifecycle source | Gates reviewed; no build or MSI execution in this audit | Operational composition and secure managed MSI lifecycle incomplete |
| Monitoring | Manual/stored/imported records; disabled helper/outbox contracts | Source explicitly returns collection unavailable | No native employee-collection pipeline |
| Deployment | Pinned Docker recipes, HTTPS proxy, secret mounts, recovery runbooks | Static configuration inspection | No current Linux runtime, staging, TLS, backup restore or production evidence |
| GitHub preservation | Configured origin and cached remote refs | Offline Git inventory | Recent work is not protected by a commit/push; hosted backup not verified |

**Four High findings** are counted by distinct root problem: H1 uncommitted preservation exposure, H2 standard MSI removal lacks enforced authorization, H3 incompatible schema acceptance across application/deployment consumers, H4 an ungated CI release-transfer recipe with an HTTP API target. H2 is a confirmed installer security-control gap; H1 is a preservation risk; H3 is a conditional compatibility defect; H4 is a confirmed source-level release-control gap whose live job activation is unknown. **No confirmed Critical vulnerability** was established. This is not a comprehensive penetration-test or zero-vulnerability statement.

Immediate order: preserve reviewed source with CI trigger review before any push, reconcile schema/auth compatibility, approve isolated test infrastructure, complete the existing native build after the reboot gate, and qualify real broker/service/MSI operations before collectors or release publication.

## 2. Current architecture and inventory

```mermaid
flowchart LR
  Web[React browser UI] -->|same-origin HTTPS /api/v1| Proxy[Nginx proxy: packaged source]
  Proxy --> API[FastAPI API]
  API --> PG[PostgreSQL: intended persistent store]
  Setup[WinForms Setup: operational mode disabled] -. qualified elevation / IPC missing .-> Broker[C# broker + private Python worker]
  Broker -. gated native providers .-> MSI[WiX MSI + native CA source]
  Broker -. existing enrollment contract .-> API
  MSI -. manual service registration .-> Service[Windows LocalService Agent]
  Service -->|implemented HTTPS device credential heartbeat| API
  Helper[Native per-user collectors: missing] -. protected IPC / queue / ingestion missing .-> Service
  API -->|stored records and bounded exports| Web
  Ubuntu[Ubuntu deployment target: not accessed] -. proposed Docker runtime .-> Proxy
```

Solid connections describe source-level contracts, **not proof that these components ran together in deployment**. Dotted connections are incomplete or qualification-gated. The existing enrolled workstation was not used as a test target.

| Layer | Observed version/contract | Authoritative current source |
| --- | --- | --- |
| Web | App 0.1.0; lock: React/React DOM 19.3.0, Vite 6.4.6, TypeScript 5.8.3, typescript-eslint 8.73.0, ESLint 9.39.5, QRCode 1.5.4 | `apps/web/package.json`, `package-lock.json`; `frontend-lock-versions.json` |
| API | App 0.1.0, Python >=3.12; manifest ranges differ from exact Linux pins | `apps/api/pyproject.toml` |
| Linux API lock | FastAPI 0.143.0, SQLAlchemy 2.1.4, Alembic 1.20.0, Pydantic 2.14.1, WebAuthn 2.6.0, cryptography 50.0.2, Pillow 13.0.0, ReportLab 5.0.1 | `deploy/docker/backend/requirements.lock` |
| Agent | Package/protocol 0.1.0; Python >=3.12; pywin32/psutil Windows extras, PyInstaller build extra | `apps/agent/pyproject.toml`, `apps/agent/src/lingaasys_agent/` |
| Setup | C#/.NET Windows Forms, Python worker/coordinator, Windows trust/pipe APIs, C++17 x64 CA, WiX 4 source | `apps/agent/packaging/windows/`, `apps/agent/scripts/` |
| Database | PostgreSQL target; SQLite used for isolated API/source-contract tests | `apps/api/app/core/database.py`, `apps/api/migrations/` |
| Deployment | Digest-pinned Python 3.12.16, Node 22.23.5, Nginx 1.30.6, PostgreSQL 18.7 images in recipes | `deploy/docker/base-images.env`; image availability/runtime not requalified |

Observed audit interpreter: Python 3.12.10; Node 24.20.0. Shared installed API packages include FastAPI 0.143.0/SQLAlchemy 2.1.4 but cryptography 45.0.7, Pillow 12.3.0 and pyOpenSSL 25.3.0, below current manifest minimums. Tests use the separately asserted qualified overlay; the shared environment is not remediated. Installed pywin32 312, psutil 7.2.2, PyInstaller 6.22.3 and pytest 8.4.2 were inventoried as package metadata only.

Dependency versions are observed manifest/lock values, not current advisory clearance. The user's external npm advisory-disclosure refusal remains in force; no advisory query, package installation or environment update occurred. The shared Windows environments are not the Linux lock or a qualified signed Agent build environment.

Inventory is based on all 657 baseline non-ignored files, not just committed files: 429 tracked plus 228 untracked; 20,176,081 bytes total. Model and migration inventories are AST-derived without importing runtime configuration or connecting to a database. API inventory counts decorated declarations (including aliases), not 161 independently certified operations. Generated metadata and old assets are included in the file count, not misrepresented as features. The 20 PageId values were extracted from the actual navigation union; detail/auth states add screens without adding primary page IDs.

## 3. Complete route/module inventory

Legend: **S** implemented/source inspected; **T** covered by the current isolated API suite within its assertions; **H** historical browser evidence only; **P** partial; **B** unavailable/blocked. For every row, rendering, mobile behavior and full keyboard/accessibility acceptance are **NOT freshly verified**. No row is certified production-ready merely because tests pass.

Primary route registry: `apps/web/src/navigation.ts`; dispatch/permission boundaries: `apps/web/src/App.tsx`; URL/detail/account context: `apps/web/src/lib/routes.ts`. Backend mounting: `apps/api/app/main.py`. All API names below are relative to `/api/v1` unless noted.

| Page or state | Actual frontend and API connection | Supported behavior and data | Status / exact limit |
| --- | --- | --- | --- |
| Dashboard | `components/Dashboard.tsx` -> `api.monitoringSummary`; `domains/monitoring/router.py` summary | Stored/scoped device and observation summary, date/refresh/error states, card navigation | S/T/H; heartbeat-derived presence, not native activity or collector health |
| Departments/list/detail | `Departments.tsx`, `department-employee-directory.ts`; `domains/departments/router.py` | Persisted department CRUD, membership/counts, scoped pagination/search, contextual detail | S/T/H; responsive directory cards in `directory-cards.css`; no current visual proof |
| Employees | `Employees.tsx`; `domains/devices/router.py` employee endpoints | UUID-based directory, category/EC identity, create/update/deactivate, assignment constraints, filters/pages | S/T/H; employee category does not implement organizational hierarchy |
| Employee 360 | `EmployeeDetail.tsx`, `EmployeeActivityTimeline.tsx`, `EmployeeEndpointSecurity.tsx` | Eleven overview/security/history/monitoring tabs with scoped links and explicit unavailable states | S/P/H; monitoring tabs do not create missing native telemetry |
| Devices/Unassigned | `Devices.tsx`, `DirectorySelect.tsx`; `domains/devices/directory.py`, router/service | Server-scoped status counts, search, department/employee pickers, pagination, confirmed assignment | S/T/H; one status group and responsive cards preserved; no current screenshot acceptance |
| Device details/security | `DeviceDetailsDrawer.tsx`, `DeviceCredentialActions.tsx` | Inventory/heartbeat/history, authorized credential/replacement operations; technical details kept here | S/T/H; no current service-account or endpoint enforcement proof |
| Attendance | `MonitoringPage.tsx`, `monitoring/AttendanceEditor.tsx`, `AttendanceHistory.tsx` | Gated manual attendance, corrections/history; foundation API `/attendance/records` | S/T/P; no automatic Windows presence-to-attendance pipeline |
| Activity | `MonitoringPage.tsx`, `monitoring/MonitoringDirectory.tsx`; `/monitoring/activity`, employee activity | Authorized stored/imported observations with date/scope/pages | S/T/B for collection |
| Applications/domains | Same directory; `/monitoring/usage/directory`, `/monitoring/usage/summary` | Stored minimized application/domain events, filtering/summary/export under access grant | S/T/B for collection; no browser history/URL collector |
| USB | Same directory; `/monitoring/usb-events` | Root-only stored/imported event reads/exports | S/T/B; no native USB detection |
| Screenshots | `monitoring/MediaViewer.tsx`; foundation list/content/delete/import | Scoped private stored-image access, expiry and access authorization | S/T/B; no endpoint capture; no employee image was accessed |
| Live View | `monitoring/LiveView.tsx`; `/live-view/sessions*` | Request/approval/control-plane records | P/B; endpoint consent transport, streaming and remote control absent; start refuses |
| Productivity | `Productivity.tsx`, foundation analytics; `domains/productivity/` | Persisted categories/rules and summaries from approved stored inputs | S/T/P; not a verified measurement of employee performance |
| Alerts | `GovernancePage.tsx`; `/alerts*` | Stored events, manual evaluate/transition/history under scope and permissions | S/T/H; not scheduled endpoint detection/automatic delivery |
| Policies | `Policies.tsx`; `domains/policies/router.py` | Scoped CRUD/validation, initial-load retry and no false-empty on read failure | S/T/H; policy configuration is not native enforcement |
| Reports | `GovernancePage.tsx`, `lib/report-columns.ts`, `reports-layout.css`; `/reports`, `/reports/export/pdf` | Kind/search/date/page filters; bounded CSV/PDF with export permissions | S/T/H; no demonstrated scheduler, emailed reports or complete current visual matrix |
| Audit Log | `GovernancePage.tsx`; `/audit`, legacy admin audit | Authorized administrative audit listing/filter/pages | S/T/H; some legacy audit visibility remains root-only; no universal scoped audit export |
| Users | `AdministrationPage.tsx`; `domains/admin/router.py` | Administrative account CRUD/reset/scope management with root/freshness protections | S/T/H; global admin-directory read policy unresolved (not automatically an isolation vulnerability) |
| Roles/permissions | `GovernancePage.tsx`; `/roles*`, permissions catalog | Role editing/deletion with escalation checks and session invalidation | S/T/H; draft delegation model is not a shipped multi-tenant authority system |
| Agent Downloads | `AdministrationPage.tsx`, `agent-downloads.css`; `domains/agent_artifacts/` | Release selection/unavailable/retry; byte/size/header/digest-checked blob download | S/T/H; no approved signed/native-qualified production installer demonstrated |
| Settings | `Settings.tsx`, `EmailTransportForm.tsx`, `OrganizationLogoForm.tsx`; `domains/settings/` | Organization, security, notifications/SMTP, privacy/retention, immediate appearance; API-confirmed saves/discard | S/T/H; SMTP live delivery and retention purge scheduling not established |
| My Account | `AdministrationPage.tsx`, account sections in `lib/routes.ts`; `/auth/profile`, `/auth/password` | Profile/password server-confirmed changes, discard, pending guards, reauthentication | S/T/H; no complete session-device inventory/self-service recovery portal |
| Login/bootstrap/MFA/password-change | `AuthPreview.tsx`; auth/challenge/TOTP/WebAuthn endpoints | Password-first flow, mandatory MFA, recovery codes, expired-session return, masked input | S/T/H; real browser/authenticator/deployed cookie behavior unverified here |
| Global Search | `GlobalSearch.tsx`, client directory methods; scoped directory APIs; `/search` also exists | Debounced authorized results, partial-source error message, first-20 guidance, Escape/Arrow/Enter navigation | S/T/H; not an unrestricted full-index search or complete-data promise |

Shared UI source includes Skeleton, Toast, dialogs/focus utilities, theme CSS, date formatting and route/session controllers. Source contains loading/empty/error/denied states and action guards in the inspected modules. That does not establish every handler, screen state, sort order or target size. Server APIs support real persisted administration data; fixture browser data in historical tests must not be mistaken for live employee data. A generic sorting control or export is not invented for modules that do not implement it.

## 4. Verified completed functionality — bounded meaning

Verified **within current source/isolated API evidence**, not production deployment:

- Password/TOTP challenge, recovery-code consumption, session invalidation, scoped authorization and refusal contracts have executable implementations and tests. See sections 8 and 16 for actual current run status.
- Department/employee/device persistence, UUID assignment, search/page/count contracts and backend scope checks exist; `domains/devices/directory.py` centralizes inventory predicates rather than trusting browser counts.
- Existing Agent enrollment issues a separate random device credential and UID/UUID binding; heartbeat authenticates that credential. `domains/devices/service.py:188`, `router.py:294`, `router.py:390`.
- Logo decoding validates actual images and normalizes them before storage; `domains/settings/images.py`, `tests/test_logo_validation.py`. This audit did not upload to an operational organization.
- Report exports have explicit authorization/escaping/bounds; `domains/governance/router.py`, `pdf.py`. PDF limits include 1,000 rows, 100 pages, 15 seconds and 10 MiB; CSV export is capped separately. These are code limits, not load-test results.
- Download availability requires a separately pinned signed release approval, not merely a published catalog flag; `domains/agent_artifacts/release_policy.py:23`. Client download integrity checks remain in `lib/api/client.ts`.

No new whole-UI, Windows installed-service, TLS, PostgreSQL, physical authenticator or deployment completion claim follows from these findings.

## 5. Partial functionality

Setup has real coordinator/native-adapter/trust/IPC/journal code, but its production composition is deliberately denied. The outbox and session/helper authentication foundation have meaningful minimized-data contracts but no integrated native sampler/uploader/persistent protected journal. Installer lifecycle tables, transactional start/outcome source and native permit producer exist, but their PostgreSQL and native authority boundary are unqualified.

Monitoring includes legacy stored tables and a separate access-controlled foundation. A page showing records or a synthetic signed receipt does not fill in a missing collector. The deployment recipes are hardened packaging source, not an attestation of currently running Ubuntu/Docker services. Passkey replacement is implemented, but additive multi-authenticator management is not.

## 6. Missing functionality

- Operational signed Setup/broker/worker bootstrap, protected deployment-policy loader, complete dependency closure and actual cross-account activation.
- Genuine service-origin challenge/heartbeat/backend evidence producers and final durable verified-completion/recovery authority; synthetic callback success remains insufficient.
- Qualified execute-sequence enforcement in a shipping MSI, legacy cached-package transition handling, all native repair/upgrade/rollback paths and an independently approved enterprise recovery mechanism.
- Organization-scoped multi-device enrollment policy API/schema/redemption implementation. General grants bind to the first device; raising `max_uses` is not a substitute. Employee-specific enrollment's five-device contract is separate.
- Actual per-user Windows session/active-idle, foreground application, domain, USB, screenshot and Live View collectors/transport. No automatic attendance or scheduled productivity-report delivery is established.
- Add Passkey, credential naming/listing/individual deletion, passwordless-first login and a full self-service recovery/session-management portal.
- An approval-gated, offline-disclosure-aware CI/release workflow, broadly reproducible reviewed Windows build lock, complete clean-machine qualification and verified remote preservation of the current tree.

## 7. Confirmed bugs, gaps and unverified concerns

| ID | Severity / type | Confirmed evidence and effect | Required correction; not performed |
| --- | --- | --- | --- |
| H1 | High, preservation | 71 tracked modifications + 228 untracked files, zero staged; current branch has no upstream. HEAD/cached remote are unchanged. `git-inventory.json` and appendix A | Review/scan explicit source scope and preserve off workstation; never blindly `git add .` |
| H2 | High, installer security gap | Shipping/LAB `LingaaSys360Agent.wxs` contains no managed CA gate; separate fragment is non-shipping. Native trust is disabled; no qualified native lifecycle run. `ManagedLifecycleGate.wxs`, `native/NativeTrustPolicy.h`, `msi_execute_authorization.py` | Finish real authority/broker/native gate, qualify every supported Windows Installer path; keep production downloads unavailable |
| H3 | High, conditional schema/availability defect | WebAuthn only accepts `c7`/`e6`; monitoring accepts `4b`/`c7`/`e6`; current chain continues through `f4 -> a2m -> a2n`; deployment only accepts `e6`. Eight direct probes reproduced acceptance/rejections without a DB | Approve one compatibility/ancestry contract, qualify it on isolated PG, update all consumers with negative/positive tests; do not just enable flags or stamp revisions |
| H4 | High, conditional CI/release-control gap | `Jenkinsfile` runs npm checks/build/package then SCP/SSH transfer without an approval stage to a hardcoded private host; the frontend API URL is HTTP. There is no input/branch approval stage in this source. Actual Jenkins jobs/hooks/runs are UNKNOWN | Separate validation from delivery, require explicit approved target/branch/artifact gate and same-origin HTTPS; review CI triggers before any push. Do not execute the pipeline here |
| M1 | Medium, session-policy gap | `absolute_session_deadline` returns no cap outside explicitly opted-in Windows loopback development; production Compose sets that opt-in false. `domains/auth/service.py:181` | Define and implement production absolute lifetime if required; do not claim configured 8h/4h values currently cap production sessions |
| M2 | Medium, reproducibility/preservation | 21 generated `obj` files are untracked candidates; no root `.gitattributes` or universal .NET output exclusions; Jenkins dependencies are not a full reviewed Windows toolchain lock | Separate generated files from source, review ignore/line-ending policy and CI in a later authorized change |
| M3 | Medium, operational resilience concern | Login/heartbeat/removal throttles use process-local structures; no demonstrated shared multi-worker limiter. `auth/router.py:60`, `devices/router.py:365` | Define topology and verify aggregate limits and memory bounds; multi-worker effectiveness is untested, not an observed exploit |
| M4 | Medium, environment drift | Shared Windows cryptography/Pillow/pyOpenSSL versions are below current manifest minimums; the audit suite uses an external qualified overlay | Provision a clean reviewed environment from manifests/locks; do not mistake overlay passes for shared-environment or frozen-runtime remediation |
| L1 | Low, distribution hygiene | Untracked public design ZIP and source backup copies are visible Git candidates. `apps/web/public/lingaasys360_codex_assets.zip`, `backups/Phase1A/` | Review provenance/content; hold out of source snapshot and public assets until approved; `vite.config.ts` already limits production brand emission and `.dockerignore` excludes ZIPs, so no secret exposure from this archive is asserted |

H3 is reproducible for a backend reporting the later revisions. It is **not** proof that the live reported MFA incident used those revisions. Actual origin/RP configuration, physical authenticators, account state and deployed revision were intentionally not inspected. No new confirmed visual defect was inferred from a source string, a truncated tool display or old screenshots. Current browser/screen-reader acceptance remains unverified.

## 8. Authentication, 2FA, passkeys and recovery

### Implemented contracts

`domains/auth/router.py` implements password-first login, pending challenges, bootstrap, logout, timeout, own profile/password and TOTP setup/verify/cancel/disable. `service.py`, `state.py`, `dependencies.py` implement account locking, security-generation binding, expiry, revocation and atomic factor/recovery consumption. Passwords use `pwdlib`/Argon2; token/recovery lookup uses hashes. TOTP secrets are encrypted with the configured server key (`core/security.py`); losing/changing that key can make factors unreadable. No operational key or factor was accessed.

Browser requests use HttpOnly cookie sessions, `credentials: include`, no-store and same-origin browser request headers. Non-browser bearer support remains. Cookie-authenticated mutations require the configured Origin plus `X-LingaaSys-Request: browser`; cookies use Secure outside development/test, SameSite Strict and `/api/v1` path. `auth/router.py:64`, `dependencies.py:27`, `apps/web/src/lib/api/client.ts:464`.

No public forgotten-password reset/emailed-reset-token API was found in `auth/router.py`. Password change and authorized administrative password reset/local root recovery are separate implemented workflows. Email OTP endpoints deliberately refuse this release; SMTP configuration does not enable email MFA. No remembered-device/session inventory or revoke-individual-session UI is established.

Browser activity refresh and 15-second policy inspection are distinct (`lib/session.ts`); polling does not itself count as real activity. Session activity is sliding/idle-bounded. Production absolute deadlines are missing as noted in M1. There is no independently implemented remembered-device/remember-me authentication policy merely because an HttpOnly cookie can restore a current session. There is no unauthenticated email password-reset endpoint; managed reset/recovery and own password change are different operations. Email OTP endpoints explicitly return unavailable, even though SMTP configuration exists.

TOTP accepts the configured time-step tolerance, then conditionally advances `last_accepted_step` to reject reuse (`service.py:593`). Setup is session/pending-bound, expires, counts failed attempts and retains the previous active factor until replacement succeeds. Recovery codes are generated once, stored hashed, conditionally consumed once and revoked on security replacement. Root/mandatory MFA disable is refused. Recent authentication gates require an MFA-strength session within five minutes (`freshness.py:14`); signing in again, rather than weakening this check, is the supported response to stale proof.

### WebAuthn actual behavior

- `webauthn_service.py:28` defaults to disabled via `core/config.py`, and requires exact configured HTTPS origin, RP ID and allowed-origin membership. Frontend `lib/webauthn.ts` also requires HTTPS/secure context and browser WebAuthn support. Default development allowed origins are HTTP, so merely toggling the flag without coordinated configuration will fail closed.
- Challenges use random 32-byte values, at most 120 seconds, purpose/user/session-or-pending/security-generation binding, one-time conditional consumption and row locking (`challenge`, `claim`). Current credentials are selected under ownership, revocation and counter checks.
- Registration/authentication call the actual WebAuthn library with expected challenge/RP/origin, public key/sign count and required user verification. Cross-origin/top-origin ceremonies are rejected. User-handle ownership is checked. Failed credential material is not echoed in errors. Counter edge cases and real synced authenticators still need physical qualification.
- `verify_registration` revokes existing credentials, disables the old TOTP enrollment, rotates recovery codes and invalidates sessions only in the successful transaction. The schema can hold multiple historical rows; the current registration workflow is **replacement**, not additive enrollment. No owned inventory/naming/individual-delete API/UI is present.
- Login requires a password pending challenge first. Browser-owned phone/hybrid QR behavior is not an application protocol; the application-generated QR configures TOTP.
- Schema guard H3 runs before WebAuthn routes on PostgreSQL. SQLite tests intentionally skip that runtime guard; passing them cannot establish later-revision compatibility.

### Supported failure explanations versus unknown live root cause

| Condition | Verified source result | Evidence / reproducible method |
| --- | --- | --- |
| Rollout disabled or invalid RP/origin allowlist | Explicit 503 refusal; a previously passkey-configured account needs supported recovery while disabled | `webauthn_service.enabled`, `service.authentication_action`; no live flag queried |
| Later PG revision `f4`/`a2m`/`a2n` | WebAuthn returns `webauthn_migration_required`; monitoring returns `migration_required` | `schema-probes/probes-final.log`: 8 audit probes, fake revision boundary only |
| Stale management login | Fresh-MFA 403 and explicit sign-in instruction | `freshness.py`; not a reason to remove MFA |
| Changed encryption key, stale setup, repeated accepted TOTP step, clock drift or used recovery | Specific fail-closed paths exist | `service.py` setup/consume/recovery; operational occurrence NOT established |
| Add/rename/delete individual passkey expected | Feature absent; replacement is offered | `PasskeySecurity.tsx`, `webauthn_router.py`, `webauthn_models.py` |
| Physical key/browser/TLS/cookie or real concurrent PG failure | Unknown | Not run and no operational account accessed |

Fix existing compatibility and recovery UX before broadening passkey features. Keep all signature/origin/UV/replay/root protections. Additive factor management requires explicit owned credential IDs/metadata, recent-factor proof, atomic last-required-factor rules, audit and real PG concurrency tests.

## 9. UI/backend integration and visual readiness

Source inspection confirms the existing route dispatch, API clients, persisted-response cache (`src/data/operational.ts`, not a fabricated telemetry source), permission guards and scoped detail links. Devices uses a single primary status group, responsive filter grid and labelled narrow-screen cards. Departments/Employees retain the directory-card CSS. Settings/Account preserve discard and synchronous pending guards; SMTP drafts are held in component memory and sanitized response metadata is used. Logo validation is server-side, not just a file-picker filter.

Global Search explicitly handles partial source failures and bounded results; its local keyboard code includes Escape/Arrow/Enter handling. Report column definitions and bounded exports exist. Disabled monitoring controls and download-unavailable states are intentional and must not become fake working buttons.

**No current production React render, screenshot matrix, keyboard browser journey, computed contrast or screen-reader test was executed in this audit.** Existing frontend units transpile TypeScript in memory, and production browser suites require built assets; those were not run under this audit's no-compilation restriction. Historical Phase 9B/10 screenshots/tests support past fixes only. Neither a static review nor an API pass establishes desktop/mobile usability now. No comprehensive WCAG claim is made.

Required next UI gate: after a separately authorized build, run existing production browser suites for all registry routes, both themes, 390/768/1280/1440px, with real synthetic API fixtures, failed/denied/loading states and visual inspection. Include account/MFA, Devices picker/assignment, Reports exports, logo preview, Search keyboard/focus and department/employee context. Treat every previously supplied screenshot issue as a product acceptance issue, not just an overflow assertion.

## 10. Windows Agent readiness

| Component | Current implementation and source | Evidence boundary / classification |
| --- | --- | --- |
| Device identity/enrollment | `identity.py`, `state.py`, `enrollment.py`; persistent UID, server UUID, separate random credential | Implemented/source-tested; no new native enrollment |
| Credentials | `credentials.py`: Windows machine-scope DPAPI; restrictive directories checked in `windows/security.py` | Implemented; current-user synthetic DPAPI history is not LocalService proof; machine DPAPI requires ACLs |
| HTTPS | `transport.py`: default certificate/hostname trust, redirect refusal, bounded timeout/fixed diagnostics | Implemented/source-tested; actual LocalService CA/store access unqualified |
| Heartbeat | `heartbeat.py`, `service_runtime.py`; same-bound state/payload/transport, 60s defaults, authentication pause and bounded retry | Implemented/source-tested; server-received heartbeat does not independently prove SCM/native collector health |
| Service | `windows/service.py`, `win32_service.py`; LocalService entry, startup/stop, failure recovery source | Native installed identity/DPAPI/ACL/start/boot/crash/outage proof BLOCKED |
| Duplicate/persistence | `instance.py`, state/file locks; runtime pins enrolled binding | Source-tested; installed cross-process/reboot qualification absent; not administrator tamper prevention |
| Metadata | `metadata.py`, runtime inventory | Device inventory implementation; interactive user identity is not employee authorization |
| Offline buffering | `telemetry_foundation.py`: bounded outbox/HMAC/sequence/retention/checkpoint contracts | Partial, disabled/unwired; no real protected persistent journal/uploader/idempotent ingestion |
| Update | `update_preflight.py` version/digest refusal | Preflight only; execution false, no operational atomic updater/rollback |
| Logs/errors | `diagnostics.py`, `logging_config.py` fixed/sanitized diagnostics | Source protections; disk-full/power-loss/installed log ACL qualification missing |

No current enrolled Agent identity, credentials, DPAPI blob, logs or service state were accessed to produce this matrix. Earlier operator-reported heartbeat success is historical and is not reattested. Keep the workstation out of installation, uninstall, crash, credential and native service qualification.

## 11. Windows installer and native-build readiness

The actual Setup is deliberately unavailable, not merely missing a cosmetic success page. Exact blockers are in executable source:

- `packaging/windows/setup/Wizard.cs` separates synthetic validation and operational mode; operational Next is disabled. `OperationalSetupClient.cs` cannot turn transport success into installation success.
- `activation/OperationalBrokerHost.cs:189` always refuses qualified deployment/composition; its normal `--serve` entry does not activate a privileged host. `OperationalBrokerLauncher.cs` checks that gate before elevation. Do not remove these throws as a shortcut.
- `setup_installation.py:272` coordinates MSI -> enrollment/protected credentials -> manual service/proof -> automatic-start staging, journals recovery and keeps final installation success false without qualified evidence.
- `windows/setup_operations.py` has concrete Windows Installer/SCM adapters behind `UnqualifiedAuthority`, held package hashes and strict service/identity readback; no production authority factory is composed. `installer_backend.py`, `operational_worker.py` are real source but do not supply trusted signed bootstrap/stream composition.
- `service_installation_proof.py` validates role-separated signed claims and matching Unassigned/backend observations. Actual challenge/receipt producers and service-origin collection are not supplied by an arbitrary callback or signed synthetic fixture.
- `lifecycle_backend.py`, API `installer_lifecycle/service.py`, `msi_authority.py` and C# `MsiAuthorizationChannel.cs` define durable start/permit/outcome boundaries. The default gates refuse; no shipping listener/native authority has been qualified.
- `BrokerImageLease.cs`, `HeldImageIdentity.cs`, `DependencyClosure.cs`, `ApprovedPackageLease.cs`, `TrustProbe.cs` use actual Windows file/trust/identity primitives. Positive signed publisher/deployment/ancestor lifetime/dynamic dependency closure, worker packaging, cross-account UAC/token/pipe and recovery proof remain absent/unqualified.

### MSI path coverage

| Path | Existing source/package boundary | Actual qualification |
| --- | --- | --- |
| File/protected-directory install and service registration | `LingaaSys360Agent.wxs`: manual/demand LocalService; no MSI service start | Authoring/source reviewed; native registration not run |
| Standard interactive/silent uninstall | LAB package has no authorization CA; CLI code does not cover direct MSI | Confirmed H2; NOT SECURED |
| Repair/reinstall, feature/component removal | `msi_lifecycle.py` classifier and native action-state/context source | Not an execute-path proof; native tests absent |
| Major upgrade/old-product removal | Non-shipping sequence validator accounts for early mutations | No qualified upgrade/removal transaction or cached-product transition |
| New native CA integration | `ManagedLifecycleCA.cpp/.h/.def`, `NativePeer.cpp`, `NativePermit.cpp`, `ManagedLifecycleGate.wxs` | Real C++ source; disabled trust; no qualified compiled candidate demonstrated |
| Rollback/commit/partial failure | Recovery/outcome entry points and durable pending records; source sequence checks | No power-loss/native compensation or independent offline recovery qualification |
| Cached legacy packages | Cannot be retrofitted by changing current authoring | Explicit release blocker; supported transition/recovery policy required |

Four declared exports are `PrepareManagedLifecycle`, `BeginManagedLifecycle`, `RecordManagedRecovery`, `RecordManagedOutcome` (`native/ManagedLifecycleCA.def`). The builder `scripts/build_native_msi_candidate.py` pins tools/source bytes, requires all headers/import/static-CRT libraries, builds x64, checks exports, freezes source and inspects MSI Binary/CustomAction/InstallExecuteSequence without installing. Compiler/security flags include `/MT /W4 /WX /O2 /GS /guard:cf /sdl`, ASLR/NX/high-entropy VA and constrained dependency loading. Source flags are not a verified PE/DLL until compilation and binary inspection actually happen.

Phase 2O same-day evidence before this audit verified Build Tools **17.14.45 / 17.14.37906.3**, MSVC directory **14.44.35207**, compiler **19.44.35230.0**, linker **14.44.35230.0**, valid Microsoft signatures, and all **30** required compiler/SDK/UCRT/CRT paths. The evidence is `LingaaSys360-Phase2O-InstalledVerification-20261129-125212` under TEMP. Windows then had 14 pending rename entries; VS itself reported no reboot required. This audit does not repeat the toolchain audit, clear those entries or authorize reboot. The prior no-pending-reboot build gate remains unresolved; no DLL/MSI compilation was initiated.

Known prior artifacts are diagnostic/unsigned LAB outputs, not approved releases. Phase 2I Agent EXE SHA-256 `d6ad6dce1b4327198469816dc2f257458e2fd382f69819e78c206f6e6a009267`; Phase 2K LAB MSI SHA-256 `a6f564f17d13cc372c8d9e6bf6551aad85402b9a0ee349222ea02e3e9a6abacf`. Those values are historical evidence, **not fresh artifact rehashes**. They must be reverified before any future approved use. No additional preview, diagnostic executable or installer was produced here.

Operational Setup requires actual native core service acceptance first, then trusted composition/authority/receipts, native execute-path and enterprise recovery qualification, approved signing and separately authorized release approval. A local administrator or offline OS recovery environment cannot be absolutely prevented from removing software; no such protection is promised.

## 12. Monitoring pipeline readiness

Source boundary: `telemetry_foundation.py` -> missing native adapter/journal/uploader -> missing device-authenticated telemetry ingestion -> stored models/foundation reads -> UI/reports. Existing `/monitoring/observations/import` and screenshot import are authorized **operator import**, not Agent ingestion. Never put an administrator token into a collector.

| Feature | Real native collector | Agent queue/delivery | API/storage/display | End-to-end status |
| --- | --- | --- | --- | --- |
| Online/offline | Heartbeat/device metadata source exists | Existing authenticated heartbeat | `AgentHeartbeat`, scoped server-time counts and Devices/Dashboard | Source/API implemented; actual installed service not qualified |
| Active/idle | Missing WTS/interactive-session sampler | Disabled helper/HMAC/outbox contracts only | Stored observation reads/summary exist | Missing native-to-API chain |
| Windows login/logout, attribution | Missing multi-session adapter | Generation/SID/session checks are synthetic contracts | `ObservedUserSession` and assigned-device history are not authenticated employee attribution | Missing |
| Applications | Missing foreground adapter | Allowlisted basename contract only | Stored application observations/rules | Partial, not collection |
| Domains | Missing reviewed browser/OS adapter | Allowlisted domain contract only | Stored domain observations/rules | Partial; no URL/history collection |
| USB | Missing | No native event delivery | Root-authorized stored/imported event model/list/export | Partial |
| Screenshots | Missing; foundation rejects screenshot frames | No capture transport | Private stored-image authorization/expiry/import | Partial; no capture in active or idle time |
| Live View | Missing stream/consent transport | No operational stream/control | Request/session records; native start unavailable | Control plane only |
| Attendance | No automatic collector | No automatic conversion | Manual attendance/corrections/history | Manual record function; not automatic attendance |
| Productivity/daily-weekly-monthly | No complete input pipeline | Missing real events | Date-filtered summaries/CSV/PDF over stored data | No automated schedule/delivery/native accuracy proof |
| Alerts/notifications | No complete endpoint detection | No automatic event/dispatch transport | Stored/manual evaluate, history, configuration, SMTP administration | Manual/configuration only; no automatic mail qualification |
| Realtime dashboard | No live employee telemetry | Heartbeat only | Persisted/refreshable summary and presence derivation | Not a realtime monitoring engine |

Before collection: approve transparent disclosure, lawful organizational policy, Windows user/session attribution, RDP/lock/disconnect semantics, retention/deletion, minimization and scoped access. Device assignment, hostname/IP, Windows SID or employee category alone cannot grant collection/read authority. Session 0 is not an interactive desktop. Require event IDs/idempotency, bounded disk-full/crash-safe buffering and authenticated per-device ingestion before building more display features. USB/screenshots/Live View remain separate approvals rather than automatic additions to active/idle work.

## 13. Database, migrations and backend readiness

`models-migrations.json` records 54 declared tables. Main groups:

- `app/models/entities.py`: users/roles/permissions/departments; sessions/pending auth/TOTP/recovery; employee/device/assignment/heartbeat/enrollment/removal; legacy monitoring; policy/alert/audit/settings/organization; productivity identities/rules/usage; draft organization/delegation tables.
- `domains/auth/webauthn_models.py`: credential public keys/counters and bound challenges.
- `domains/monitoring/models.py`: attendance/revisions, observations, read authorizations, private screenshots, Live View records.
- `domains/installer_lifecycle/models.py`: policy, operation, immutable start claim, receipts; `msi_authority.py`: native permit rows.

There is one source chain ending in `a2n2026112301`; see appendix B. `f4`, `a2m`, `a2n` are draft/unqualified here. Source chain order and model presence do not establish applied catalogs. No operational `alembic_version`, table or data was queried. Deployment only accepts empty -> e6 through its explicit approval/system-ID guard; this is intentionally not `upgrade head`.

Installer lifecycle uses PostgreSQL-only runtime checks, issuer -> session -> policy -> device -> operation lock order, unique reservations/claim constraints, signed bounded scope, current MFA/session/policy/device validation and transactional audit/claim/receipt changes. Same semantic retry reconciles one claim; failed/uncertain/completion-pending records retain reservation. `a2m` adds transition/append-only triggers; `a2n` adds native permits and append-only history. Destructive history downgrade refuses. None of this was applied or durability-qualified in this audit.

`NativeMsiAuthority` adds attested MSI transaction context and signed permit production behind an unqualified default gate; deployment/attestor/signing providers are not operationally provisioned. General lifecycle API responses keep `execution_allowed=false`, `installation_success=false`. Pending/completion observations are not final installation-success receipts. Current deletion/recovery/issuer policy must be qualified before a signed native capability can authorize real mutation.

Current SQLite tests intentionally replace the new lifecycle PG clock/dialect boundary for sequential contract tests; they do not execute PostgreSQL row locks, partial-index behavior, triggers, catalog grants or crash recovery. Four real PG lifecycle tests exist in `tests_postgres/test_40_installer_lifecycle.py`: concurrent start winner, rollback, append-only claim, one-use/append-only native permit. They are **not run**. The separate runner `scripts/verify_mfa_postgres.py` expects a specifically isolated Linux PG18 target and guarded manifest; an arbitrary local/staging DSN is not a substitute.

Other backend boundaries inspected: user/department scope (`auth/department_scope.py`), device counts/assignment/history, bounded report exports, sanitized validation (`core/errors.py`), audit redaction (`core/audit.py`) and request budgets (`core/monitoring_limits.py`). No general background collection/scheduler/worker framework was found in the inspected entrypoints/Compose; live event processing, operational purge scheduling and scheduled email reports are not certified.

Single-deployment/department scoping is implemented. This is not a complete SaaS tenant-isolation architecture: draft organization/delegation persistence does not create organization-wide enrollment or arbitrary tenant support. The global administrative-account read policy needs an explicit business/security decision before broad delegated administration.

## 14. Git/GitHub preservation and reproducible development

### Current offline facts

| Item | Observed |
| --- | --- |
| Branch | `dev/agent-core-integration`, **no upstream** |
| HEAD | `5918aa766495995164494d62b33fce1f5dd64a29` |
| Remote | `origin = https://github.com/rajendrandevops/LingaaSys360.git`; no embedded URL authentication detected |
| Local main / cached origin/main | Both at HEAD; local feature branch also at that commit |
| Commits ahead of cached origin/main | None at the shared HEAD; current working-tree work is outside commits |
| Hosted state | UNKNOWN: no fetch, API access, remote authentication, visibility or ownership check performed |
| Before this report | 71 modified tracked files, 228 untracked files, zero staged; no tracked deletion in the observed status |
| Non-ignored file bytes | 20,176,081 across 657 originals; largest file 2,834,306 bytes |
| Object storage | `git count-objects -v`: 17,301 KiB loose + 529 KiB packed (approximate Git-reported disk size, not full checkout/dependencies) |
| Git LFS / line endings / CI | No `.gitattributes`; no demonstrated LFS requirement at observed source sizes; no `.github/workflows` |

The destination exists in local configuration; it is **not proven to be the correct authorized/private usable backup**. Root `Jenkinsfile` exists: before pushing, verify whether remote hooks or branch jobs would run its ungated transfer stages. Do not assume a backup push is operationally inert. Remote branch protections, latest remote commits, permissions and hosted integrity are unknown. Do not report the project as safely backed up merely because `origin` exists. Cached refs cannot establish current remote freshness. No unexpected local branch divergence is shown; the principal exposure is uncommitted work and unknown hosted state.

Appendix A lists all changed paths. Proposed scopes are in `proposed-commit-scopes.json` and NUL-separated `proposed-*.paths` files in the evidence directory. They are **candidates**, not approved staging lists or secret certification. Current groups: web 85, Agent 90, API 38, deployment 33, documentation 26; 27 additional paths are held for review (21 generated obj files, four Phase1A backup fragments, one spec backup and one public ZIP). The new master report must be added to the documentation scope only after final review.

### What to preserve and what never belongs in GitHub

Preserve reviewed source, manifests/locks, native/WiX/CMake/build scripts, public branding with provenance, synthetic tests, migrations, safe deployment SQL/examples, source contracts and documentation. Deployment `provision.sql`/`grants.sql` are source, not database dumps; the nested ignore file explicitly permits them. Do not omit these or the untracked installer/auth/lifecycle files from a reviewed source snapshot.

Never stage operational `.env`, passwords/tokens/private signing keys, real enrollment state/DPAPI blobs, employee DB dumps/screenshots/logs, deployed TLS keys/certificates or secret mounts. Never stage venv/node_modules, downloaded Microsoft layout, TEMP evidence containing future operational data, generated `obj/bin` caches, unapproved EXE/MSI/preview archives or production credential backups. Operational Agent state is outside this source audit and must not be exported for another developer machine.

`.gitignore` already covers dotenv, keys/certificates, common DB/log/backup types and Agent dist/build. `deploy/docker/.gitignore` excludes local secrets/backups/resolved environments. However 21 old `obj` files remain untracked candidates, and the root does not generally exclude all .NET `bin/obj`. This audit does not edit ignores or hide evidence. Review the public design ZIP, `backups/Phase1A/*` and `pyinstaller.spec.backup.*` before deciding whether safe source backup fragments belong anywhere in the repository. Preserve questionable items separately under approved local recovery policy, not by deleting them.

A local fixed-pattern scan checked **379** non-test, non-generated text files for private-key material markers, GitHub/AWS token shapes and credential-bearing URL literals: **zero matches**. Values were never recorded. This excludes operational/ignored data, tests, media, archives and history; it is not entropy scanning, employee-data inspection or proof of a secret-free repository/history. Test credentials are synthetic by convention, not automatically safe to push without review. No external secret/advisory service was contacted.

### Proposed snapshot strategy — approval required, not executed

1. Keep the current working tree and existing recovery artifacts intact. Review H1 scope, provenance and scan results. Validate remote owner, visibility, access, Jenkins/webhook/branch-trigger effects and history-secret policy before any network Git operation.
2. In a separate authorized change, harden generated/secret exclusions and document line endings without blindly renormalizing existing files. Complete an approved offline staged/history secret review; remediate/rotate any discovered real secrets before publishing history.
3. Proposed branch: `backup/master-audit-20261129`. Proposed logical commits: reviewed web/lock/UI tests; Agent/native/build source; API/lifecycle/migrations/tests; deployment source; documentation/audit. Avoid committing generated outputs or the hold list. Keep cross-layer dependencies in the same reviewed snapshot before qualification/release use.
4. Use explicit NUL path lists, not blanket add. A source-level manifest plus SHA-256 evidence should identify the final reviewed snapshot. Separately approve encrypted off-workstation backup of safe source/recovery materials; no backup or private key copy was performed here.

Example commands **only after approval, CI-trigger review and manifest/history secret review** (not executed). These create a new branch and explicit logical commits; they do not reset or discard the dirty tree. Do not run the loop with unreviewed path lists. Each group must be reviewed before its commit; do not execute all commits as an unattended script.

```powershell
$auditEvidence = 'C:\Users\Admin\AppData\Local\Temp\LingaaSys360-MasterAudit-20261129-130257'
git switch -c backup/master-audit-20261129

# Repeat this block ONE reviewed group at a time, using the mapping below.
$group = 'web'
git --literal-pathspecs add --pathspec-from-file="$auditEvidence/proposed-$group.paths" --pathspec-file-nul
git diff --cached --check
git diff --cached --name-only
git diff --cached --stat
# Complete staged content/secret/provenance review; then:
git commit -m "Preserve reviewed web application and UI refinements"

# Subsequent separately reviewed groups/commit messages:
# agent: Preserve reviewed Agent service and installer source foundations
# api: Preserve reviewed API security and draft lifecycle migrations
# deployment: Preserve reviewed deployment recipes without operational secrets
# documentation: Preserve master audit and reviewed development evidence
# For documentation use proposed-documentation-with-master.paths instead.

# Only after all source/history/remote/CI/publication gates pass:
git push --set-upstream origin backup/master-audit-20261129
```

For the documentation group, the exact add form is:

```powershell
git --literal-pathspecs add --pathspec-from-file="$auditEvidence/proposed-documentation-with-master.paths" --pathspec-file-nul
```

The Agent/API/deployment groups use the same add syntax with `agent`, `api`, `deployment` respectively, followed by the exact reviewed commit messages above. Do not include `proposed-hold_review.paths`. A later approved ignore/CI correction is its own reviewed change before a network push; its path scope is not preauthorized by this audit. The push command is a proposal, not proof the destination is safe/reachable or that automatic Jenkins actions are disabled.

### Existing CI/CD and documentation drift

`Jenkinsfile` is an actual CI definition: environment checks -> `npm ci` -> frontend check -> editable Python API/dev dependency installation in `.jenkins-venv` -> Ruff -> fixture tests -> another frontend build -> tar packaging -> SCP and SSH existence check. `disableConcurrentBuilds` and strict SSH host-key checking are present. There is no explicit approval/branch gate before transfer, no native Windows/MSI/PG/physical WebAuthn gate, no complete clean locked Agent environment, and no release signature/byte-bound approval in this pipeline. The HTTP API target conflicts with the newer same-origin HTTPS Docker recipe. `npm ci` here also lacks the newer Dockerfile's `--no-audit --ignore-scripts` choices; do not run it under the user's blocked external-advisory disclosure policy without review. No Jenkins job, key or server was accessed.

`README.md` still says no deployment workflow and describes Email OTP in its architecture link, whereas current source contains this transfer pipeline and explicitly disables Email OTP. Treat those as confirmed documentation drift. A source-preservation push must first account for external Jenkins/webhook behavior; this audit cannot prove no job will trigger. Do not reuse Jenkins production/deploy credentials for a backup or test.

## 15. Security assessment

**Confirmed Critical: 0. Confirmed High findings: 4 across installer security, CI release control, preservation and compatibility. H2 is an installer security-control gap; H4 is a conditional CI release-control gap, not proof that a job ran or a host was changed.** Do not inflate missing native qualifications into proven exploits, and do not treat no Critical finding as an all-clear.

Source controls present: Argon2/password policy, encrypted factor/SMTP storage, token hashes, security-generation revocation, recent MFA, root-only USB/sensitive actions, scoped directory/report data, CSRF Origin/header checks, exact CORS allowlist, packaged CSP/framing/nosniff/referrer headers, no-store private API data, normalized bounded image upload, export formula/XML escaping and resource limits, verified HTTPS/redirect refusal, protected DPAPI/ACL contracts, release signature/hash gates and default-denied native activation.

Qualification gaps: physical WebAuthn and deployed RP/origin/cookies/TLS, real multi-worker rate control, production absolute session policy, PG locking/DDL/grants, signed positive broker/worker/dependency trust, native execute sequence and enterprise recovery, Linux image/runtime/certificate/backup restore and full current browser/accessibility coverage. CSP/nonces/headers are assessed from source; unhandled framework/external proxy error paths and all possible style/data states are not comprehensively verified. No current dependency-vulnerability-free claim is made.

Multi-tenant isolation is not inferred from department filtering; account-directory policy remains unresolved. Stored observation/read-grant/retention controls are not consent to activate hidden collectors. Password/session/DPAPI encryption does not promise privileged memory-dump or local-administrator/offline tamper resistance. Recovery must remain independently authorized and auditable rather than a universal MSI-property bypass.

## 16. Test inventory and evidence

Inventory from current files: **54 API test modules, 33 Agent Python test modules, 32 frontend `.test.mjs` files, 53 frontend browser verifier files, 5 PostgreSQL test modules and 4 Docker packaging test modules**. Native C# self-tests also exist under `apps/agent/tests/native/`; script tests exist under `scripts/tests/`. File counts are not test-case/pass counts.

| Evidence | This audit | Meaning and limits |
| --- | --- | --- |
| Complete guarded `apps/api/tests` | **981 passed**, 14 existing HTTP422 deprecation warnings; zero isolation violations | Actual ASGI/memory SQLite, qualified external libraries and root source; no PG/native/deployment inference |
| Eight direct schema compatibility probes | **8 passed**, zero isolation violations | Two e6 acceptance checks and six later-revision refusals; reproduces H3 through actual guard functions with fake DB revision boundary |
| Scoped source secret-pattern check | 379 files, zero rule matches | Limited rules/exclusions above; no history/binary/operational secret clearance |
| Git/source inventory | 657 originals captured before report | Preservation checked again at completion; no history/index mutation |
| Frontend units/types/lint/build/browser | **NOT RUN** | Existing units transpile source and browser suites use built assets; no compilation authorized for audit |
| Agent/native/SCM/MSI/virtual authenticator | **NOT RUN** | Avoid replaying old development phases or touching installed state; historical evidence is separate |
| PostgreSQL suites/DDL application | **NOT RUN/BLOCKED** | No approved isolated target; no migration or connection |
| Docker/Nginx image/runtime/restore | **NOT RUN** | No engine/service/Ubuntu/staging operation |

Current API test guard refuses network, child processes, installed ProgramData/dotenv access, service mutations and MSI mutation APIs; database connections are memory SQLite. The test process explicitly disables dotenv and validates API source precedence plus cryptography 50.0.2, Pillow 13.0.0 and pyOpenSSL 26.4.0 from the existing external overlay. It is not a Linux deployment-lock or shared-venv remediation result. Diagnostic logs are retained, including the first external schema-probe pytest discovery failure caused by parent-directory access; explicit root/confcut paths fixed that harness issue without changing application assertions.

Historical (not newly executed): Phase 10 visual/build checks; Phase 2I frontend 277/Downloads 169; Phase 2L targeted 579 and native primitive/UI 24/27; Phase 2N follow-up 681; Phase 2O pre-install 681. These results cannot be summed or relabelled as current end-to-end qualification. Phase 2M's earlier broad/targeted totals and draft PG tests likewise do not prove current PostgreSQL behavior. See the historical reports referenced by `docs/agent-phase2*.md`, `docs/final-ui-quality-phase10.md` and the user's TEMP reports for original limits.

The current safe test runner is captured in evidence; do not run arbitrary `verify_*live*`, `verify_staging_workflows.py`, `verify_service_v1_live.py` or database setup/recovery scripts merely because their filenames say verify. A guarded disposable target and explicit approval are prerequisites. Signing tests need approved test certificates/provider policy, not production private-key export. Native reboot/outage/ACL/installer tests need the approved separate endpoint.

## 17. Dependency-ordered development roadmap

No automatic implementation starts from this report. Priorities reflect risk and gates, not phase-number increments or completion percentages. Each workstream below has an explicit Definition of Done.

| Workstream / priority | Concrete next task and files | Dependencies | Acceptance, tests and Definition of Done | Allowed environment |
| --- | --- | --- | --- | --- |
| A — preservation/security, P0 | Resolve H1 snapshot scope and H4 CI transfer/HTTP target before push; retain H2 activation denial; review M1 policy and global admin-read intent. `.gitignore`, future `.gitattributes`, `auth/service.py`, native trust/lifecycle source | Named owner and publication/secret-review approval | No operational secrets/generated packages staged; CI delivery gated and publication triggers reviewed; security policy decisions recorded; no trust/MFA/TLS guard weakened; reviewed recoverable source snapshot | Current workstation for review/source changes only; commit/push require separate approval |
| B — reproducible GitHub recovery, P0 | Preserve the 299 dirty paths selectively, add requested audit, clean-machine instructions and CI source. Manifests/locks, `scripts/run_tests.py`, build scripts and deployment docs | A; confirmed remote destination/access/history clearance | Approved private snapshot exists and a fresh independent checkout builds/tests from documented reviewed dependencies without copying enrolled identity; real remote evidence and hashes retained | Workstation source work; separate clean environment for reproduction; no automatic Git operations |
| C — authentication/passkeys, P0 | Implement one ancestry-aware schema compatibility contract across `webauthn_router.py`, `monitoring/foundation.py`, deployment revision validators; decide production absolute session semantics. Then owned additive factor management if approved | Preserve baseline; qualify target schema before rollout | Current TOTP/password/recovery regressions pass; later approved revisions accepted, unknown/partial ones denied; origin/RP/UV/replay/counter/session tests, real PG races and physical authenticators; no bypass | Source/tests safely on workstation; PG/HTTPS/physical authenticator lab required for qualification |
| D — UI function/visual acceptance, P1 | Rebuild only under separate authorization; run existing route suites and fix reproduced defects in actual shared/page components | C contract; reviewed frontend environment | All registry/detail/auth states inspected at required widths/themes; controls actually perform API-confirmed operations; keyboard/focus/error/permissions verified; before/after evidence for fixes, no fake monitoring completion | Synthetic browser fixtures on workstation; deployed cookie/TLS journey requires qualified lab |
| E — backend contracts, P1 | Finish authority/proof endpoints and lifecycle completion/reconciliation; organization enrollment policy records/redemption if approved. `installer_lifecycle/*`, `devices/service.py`, `service_installation_proof.py` | C and I; organization authority decision, signing ownership | Device/session/issuer/policy-bound one-use claims; exact Unassigned/device identity; durable failure/uncertainty reconciliation; negative/revocation/replay/tenant/scope tests; no caller success boolean authorizes mutation | Workstation isolated source tests; actual PG/HTTPS authority tests in lab |
| F — Agent core, P1 | Qualify existing LocalService identity/DPAPI/ACL/TLS, same-device heartbeat, retry, duplicate process, restart/reboot and state persistence. `windows/service.py`, `service_runtime.py`, `credentials.py`, `instance.py` | Approved separate Windows identity/snapshot; synthetic HTTPS backend/CA and enrollment | Real service account starts correctly, reads only protected synthetic credentials and produces matching backend receipt after boot/outage/restart without duplicate identity; recovery retains state | Source fixes on workstation; all installed/service mutations only disposable endpoint |
| G — actual Setup/MSI, P1 | Resume existing native CA compile/static MSI after manual reboot clearance; implement signed broker/worker/bootstrap/policy composition and execute-path authority. Existing C++/WiX/C#/Python files; no new preview | F, E, I; signing/publisher/closure policy and enterprise recovery | Four real x64 exports/imports/security flags verified; compiled MSI sequence precedes mutation; standard/silent/cached/feature/repair/upgrade/rollback native tests prove exact durable authorization; genuine service proof before auto start/success | Compile/static review on workstation after separately cleared gate; native MSI only disposable endpoint; legacy cached-package coverage explicitly bounded |
| H — real monitoring, P2 | Start with disclosed WTS/session attribution + active/idle, protected journal/device-auth ingestion; then applications/domains. `telemetry_foundation.py`, new reviewed native adapters and API ingestion | F/E core identity, privacy/retention decision, PG and idempotent delivery | One transparent minimized collector produces same-identity idempotent persisted events shown in authorized UI/reports; lock/disconnect/RDP/multi-user/disk-full/offline tests; no admin token, screenshots or hidden collection | Source/contract tests on workstation; collection only approved synthetic Windows endpoint |
| I — PG schema/durability, P0 prerequisite | Approve isolated PG18 cluster/system ID/roles/storage; qualify full migration ancestry, locks, constraints/triggers, least privilege, failure rollback and crash recovery. `migrations/versions/*`, `tests_postgres/*`, guarded runner/deploy validators | Independent disposable target and cleanup/recovery approval; no staging reuse | Real SQL proves one winner, no replay, append-only history, revocation/session/issuer/policy races and rollback; compatible catalogs/grants and backup restore verified; no stamping around guards | No operational DB; actual tests strictly approved disposable PG |
| J — release/deployment, P2 after gates | Review signed dependency/tool closure, Authenticode/provider, release-authority approval, supported Windows matrix, Linux images/HTTPS/mail/restore and controlled rollout. `release_policy.py`, build scripts, `deploy/docker/*` | All applicable A–I gates; release and deployment approval | Reproducible identified source/artifacts, genuine native/PG/browser receipts, signed byte-bound approval, least-privilege deployed runtime, restore/rollback drill and monitored rollback criteria; no unsigned publication | Approved signing provider, disposable native lab and isolated Linux staging qualification; production requires separate change approval |

Safe on this workstation under a future implementation request: source changes, isolated fake/native-boundary tests, cryptographic synthetic contracts, read-only static package inspection and compilation after the pending reboot/build gate is explicitly cleared. Unsafe here: operational credentials/state, Agent installation/removal/service tests, Windows reboot/outage/crash experiments, native MSI paths or production/staging database actions. A compiler becoming available does not remove those boundaries.

## 18. Daily execution sequence

These are **ordered work sessions, not promised one-day completion estimates**. If a gate is missing, carry it forward and do independent source work; do not invent an infrastructure deadline.

| Session | Intended demonstrable result | Stop/continue rule |
| --- | --- | --- |
| Day/session 1 | Review master audit, source scope/history/secret rules, remote ownership and CI trigger effects; approve recoverable source snapshot | Stop before commit/push until publication scope and CI transfer effects are authorized |
| Day/session 2 | Reproduce/fix the shared schema-compatibility contract and approved auth/session behavior with positive/negative synthetic regressions | No migration/rollout activation without PG target qualification |
| Day/session 3 | Obtain actual owner/IDs/snapshot/network/HTTPS/CA/PG/signing lab approvals; independently resume existing native compile/static package work after manual reboot clearance | Do not assume Proxmox/VM/PG exists; do not reboot/start services automatically |
| Day/session 4+ | Real isolated PG ancestry/transaction/grant tests and real Windows core service acceptance | Fix concrete failures; preserve consumed authorization/identity and recovery evidence |
| Next eligible sessions | Compose signed broker/worker/receipt authority and qualify native install/remove/repair/upgrade/recovery | No fake success, package signing or production release before all execute paths and enterprise recovery pass |
| Following sessions | Current UI/browser acceptance; then one disclosed active/idle-to-report pipeline | No collector activation before identity/privacy/delivery gates |
| Final gated sessions | Signed release, clean reproduction, Linux TLS/mail/backup restore and separately approved deployment | Production is a separate change decision, not an automatic consequence of tests |

## 19. Production release gates

1. **Source preservation:** authorized remote/source snapshot, exact revision and source manifest, clean independent recovery, secrets/history review and CI evidence.
2. **Schema and authority:** approved compatible PG revision/roles, actual migration/lock/trigger/concurrency/revocation/crash/restore results; no SQLite substitution.
3. **Authentication:** actual trusted HTTPS/origin/RP/cookies, physical authenticators and recovery, MFA/session policy and department/administrative authorization accepted.
4. **Native service:** independent Windows endpoint/snapshot, LocalService ACL/DPAPI/TLS, same UID/UUID heartbeat/Unassigned record, automatic boot/recovery/outage/duplicate proof.
5. **Installer trust/lifecycle:** signed publisher/worker/dependency/placement/bootstrap/cross-account IPC; durable one-use native authority, verified completion and every supported MSI execute/recovery path; legacy unsupported paths explicitly resolved.
6. **Monitoring:** disclosed minimized real collectors, consent/policy where applicable, attribution, retention/deletion, authenticated idempotent ingestion/offline recovery and authorized UI/report evidence for each advertised feature. Unsupported features remain unavailable.
7. **UI/operational quality:** fresh route/state/theme/responsive/keyboard/visual acceptance; no blanket WCAG claim without full evidence; bounded exports/errors and no false-empty states.
8. **Build/release/deployment:** reviewed dependency closure/advisories under approved disclosure policy, actual artifact hashes/signatures, approved release-authority decision, Linux image/runtime/HTTPS/mail/backup restore, rollback plan and explicit publication/deployment authorization.

All gates are currently incomplete in at least one material respect. Do not publish diagnostic EXEs/LAB MSIs or interpret compile success as production readiness.

## 20. Recommended immediate next task and audit stop

**First approve a reviewed recoverable Git/GitHub source snapshot, including untracked implementation files, before more development.** This does not mean blindly staging the current tree. The next implementation task should reconcile schema/auth compatibility, while isolated PG/Windows/signing infrastructure is approved in parallel by its owners. After the independently handled reboot gate, complete the existing native build/static inspection rather than another preview. Keep activation blocked until real evidence and enterprise recovery are available.

First five concrete tasks: (1) prepare a reviewed recoverable source snapshot and confirm remote/CI trigger ownership before push; (2) gate Jenkins delivery, replace the hardcoded HTTP target with approved HTTPS/same-origin configuration and honor the no-external-advisory policy; (3) correct approved schema/auth compatibility and production session-policy gaps with positive/negative regressions; (4) approve the isolated Windows/HTTPS/PG lab and finish existing native compilation/static MSI work after manual reboot clearance; (5) compose/qualify signed broker-worker, durable PG authority, service proof and all supported native MSI/recovery paths before operational Setup or collection.

No implementation phase was started. No secret/state access, Agent/service operation, native compilation, installer/MSI execution, migration, VM/Docker/Ubuntu/staging/production operation, automatic reboot, external advisory disclosure, signing/publication or Git add/commit/push/reset/clean/restore/stash occurred. The only repository addition is this master report. Original-byte preservation evidence and final test receipts are in the evidence directory.

Audit verdict: **substantial existing application and source-tested foundations; operational installer/monitoring and production readiness remain blocked.**

## Appendix A. Exact uncommitted path inventory before this report

Status is baseline metadata, not staging authorization. `hold_review` paths must not be included blindly. The master report itself is one additional untracked documentation file.

### Modified tracked files (71)

| Path | Proposed group |
| --- | --- |
| `apps/agent/packaging/windows/LingaaSys360Agent.wxs` | agent |
| `apps/agent/src/lingaasys_agent/__main__.py` | agent |
| `apps/agent/src/lingaasys_agent/enrollment.py` | agent |
| `apps/agent/src/lingaasys_agent/heartbeat.py` | agent |
| `apps/agent/src/lingaasys_agent/runtime.py` | agent |
| `apps/agent/src/lingaasys_agent/service_runtime.py` | agent |
| `apps/agent/src/lingaasys_agent/transport.py` | agent |
| `apps/agent/src/lingaasys_agent/windows/security.py` | agent |
| `apps/agent/src/lingaasys_agent/windows/service.py` | agent |
| `apps/agent/src/lingaasys_agent/windows/win32_service.py` | agent |
| `apps/agent/tests/test_agent_backend_integration.py` | agent |
| `apps/agent/tests/test_agent_console.py` | agent |
| `apps/api/app/core/config.py` | api |
| `apps/api/app/core/monitoring_limits.py` | api |
| `apps/api/app/domains/agent_artifacts/router.py` | api |
| `apps/api/app/domains/agent_artifacts/service.py` | api |
| `apps/api/app/domains/devices/router.py` | api |
| `apps/api/app/domains/devices/service.py` | api |
| `apps/api/app/domains/settings/router.py` | api |
| `apps/api/app/main.py` | api |
| `apps/api/migrations/env.py` | api |
| `apps/api/pyproject.toml` | api |
| `apps/api/tests/test_agent_artifacts.py` | api |
| `apps/api/tests/test_frontend_ui_contracts.py` | api |
| `apps/api/tests/test_hardening.py` | api |
| `apps/web/index.html` | web |
| `apps/web/package.json` | web |
| `apps/web/src/App.tsx` | web |
| `apps/web/src/components/AdministrationPage.tsx` | web |
| `apps/web/src/components/AuthPreview.tsx` | web |
| `apps/web/src/components/Departments.tsx` | web |
| `apps/web/src/components/Devices.tsx` | web |
| `apps/web/src/components/EmailTransportForm.tsx` | web |
| `apps/web/src/components/EmployeeDetail.tsx` | web |
| `apps/web/src/components/EmployeeEndpointSecurity.tsx` | web |
| `apps/web/src/components/Employees.tsx` | web |
| `apps/web/src/components/GlobalSearch.tsx` | web |
| `apps/web/src/components/GovernancePage.tsx` | web |
| `apps/web/src/components/Policies.tsx` | web |
| `apps/web/src/components/Settings.tsx` | web |
| `apps/web/src/components/Toast.tsx` | web |
| `apps/web/src/components/auth-preview.css` | web |
| `apps/web/src/components/departments.css` | web |
| `apps/web/src/components/employee-detail.css` | web |
| `apps/web/src/components/toast.css` | web |
| `apps/web/src/components/ui.tsx` | web |
| `apps/web/src/enterprise.css` | web |
| `apps/web/src/lib/api/client.ts` | web |
| `apps/web/src/navigation.ts` | web |
| `apps/web/tests/account-ux.test.mjs` | web |
| `apps/web/tests/authentication.test.mjs` | web |
| `apps/web/tests/departments.test.mjs` | web |
| `apps/web/tests/initial-loading.test.mjs` | web |
| `apps/web/tests/monitoring.test.mjs` | web |
| `apps/web/tests/request-lifecycle.test.mjs` | web |
| `apps/web/tests/settings.test.mjs` | web |
| `apps/web/tests/verify_agent_management_browser.py` | web |
| `apps/web/tests/verify_branding_visuals.py` | web |
| `apps/web/tests/verify_dashboard_settings_browser.py` | web |
| `apps/web/tests/verify_design_system_browser.py` | web |
| `apps/web/tests/verify_device_alignment_browser.py` | web |
| `apps/web/tests/verify_initial_loading_browser.py` | web |
| `apps/web/tests/verify_login_security.py` | web |
| `apps/web/tests/verify_mfa_enrollment_browser.py` | web |
| `apps/web/tests/verify_people_alignment_browser.py` | web |
| `apps/web/tests/verify_request_lifecycle_browser.py` | web |
| `apps/web/tests/verify_responsive_workspace_browser.py` | web |
| `apps/web/tests/verify_settings_alignment_browser.py` | web |
| `apps/web/tests/verify_tabs_browser.py` | web |
| `apps/web/vite.config.ts` | web |
| `package-lock.json` | web |

### Untracked files (228)

| Path | Proposed group |
| --- | --- |
| `.dockerignore` | deployment |
| `apps/agent/packaging/windows/ManagedLifecycleGate.wxs` | agent |
| `apps/agent/packaging/windows/activation/.gitignore` | agent |
| `apps/agent/packaging/windows/activation/ApprovedPackageLease.cs` | agent |
| `apps/agent/packaging/windows/activation/BrokerImageLease.cs` | agent |
| `apps/agent/packaging/windows/activation/CoordinatorWorkerBackend.cs` | agent |
| `apps/agent/packaging/windows/activation/DependencyClosure.cs` | agent |
| `apps/agent/packaging/windows/activation/HeldImageIdentity.cs` | agent |
| `apps/agent/packaging/windows/activation/MsiAuthorizationChannel.cs` | agent |
| `apps/agent/packaging/windows/activation/OperationalBrokerHost.cs` | agent |
| `apps/agent/packaging/windows/activation/OperationalBrokerHost.csproj` | agent |
| `apps/agent/packaging/windows/activation/OperationalBrokerLauncher.cs` | agent |
| `apps/agent/packaging/windows/activation/TrustProbe.cs` | agent |
| `apps/agent/packaging/windows/activation/TrustProbe.csproj` | agent |
| `apps/agent/packaging/windows/activation/obj/Debug/net10.0-windows/.NETCoreApp,Version=v10.0.AssemblyAttributes.cs` | hold_review |
| `apps/agent/packaging/windows/activation/obj/Debug/net10.0-windows/TrustProbe.AssemblyInfo.cs` | hold_review |
| `apps/agent/packaging/windows/activation/obj/Debug/net10.0-windows/TrustProbe.AssemblyInfoInputs.cache` | hold_review |
| `apps/agent/packaging/windows/activation/obj/Debug/net10.0-windows/TrustProbe.GeneratedMSBuildEditorConfig.editorconfig` | hold_review |
| `apps/agent/packaging/windows/activation/obj/Debug/net10.0-windows/TrustProbe.GlobalUsings.g.cs` | hold_review |
| `apps/agent/packaging/windows/activation/obj/Debug/net10.0-windows/TrustProbe.assets.cache` | hold_review |
| `apps/agent/packaging/windows/activation/obj/TrustProbe.csproj.nuget.dgspec.json` | hold_review |
| `apps/agent/packaging/windows/activation/obj/TrustProbe.csproj.nuget.g.props` | hold_review |
| `apps/agent/packaging/windows/activation/obj/TrustProbe.csproj.nuget.g.targets` | hold_review |
| `apps/agent/packaging/windows/activation/obj/project.assets.json` | hold_review |
| `apps/agent/packaging/windows/activation/obj/project.nuget.cache` | hold_review |
| `apps/agent/packaging/windows/lab/Collect-AgentLabEvidence.ps1` | agent |
| `apps/agent/packaging/windows/lab/lab-manifest.example.json` | agent |
| `apps/agent/packaging/windows/native/CMakeLists.txt` | agent |
| `apps/agent/packaging/windows/native/ManagedLifecycleCA.cpp` | agent |
| `apps/agent/packaging/windows/native/ManagedLifecycleCA.def` | agent |
| `apps/agent/packaging/windows/native/ManagedLifecycleCA.h` | agent |
| `apps/agent/packaging/windows/native/NativePeer.cpp` | agent |
| `apps/agent/packaging/windows/native/NativePermit.cpp` | agent |
| `apps/agent/packaging/windows/native/NativeTrustPolicy.h` | agent |
| `apps/agent/packaging/windows/setup/ExecutionContract.cs` | agent |
| `apps/agent/packaging/windows/setup/OperationalProtocol.cs` | agent |
| `apps/agent/packaging/windows/setup/OperationalSetupClient.cs` | agent |
| `apps/agent/packaging/windows/setup/ProtectedChannel.cs` | agent |
| `apps/agent/packaging/windows/setup/Wizard.cs` | agent |
| `apps/agent/packaging/windows/setup/Wizard.csproj` | agent |
| `apps/agent/packaging/windows/setup/app.manifest` | agent |
| `apps/agent/packaging/windows/setup/broker_entry.py` | agent |
| `apps/agent/packaging/windows/setup/obj/Debug/net10.0-windows/.NETCoreApp,Version=v10.0.AssemblyAttributes.cs` | hold_review |
| `apps/agent/packaging/windows/setup/obj/Debug/net10.0-windows/Wizard.AssemblyInfo.cs` | hold_review |
| `apps/agent/packaging/windows/setup/obj/Debug/net10.0-windows/Wizard.AssemblyInfoInputs.cache` | hold_review |
| `apps/agent/packaging/windows/setup/obj/Debug/net10.0-windows/Wizard.GeneratedMSBuildEditorConfig.editorconfig` | hold_review |
| `apps/agent/packaging/windows/setup/obj/Debug/net10.0-windows/Wizard.assets.cache` | hold_review |
| `apps/agent/packaging/windows/setup/obj/Wizard.csproj.nuget.dgspec.json` | hold_review |
| `apps/agent/packaging/windows/setup/obj/Wizard.csproj.nuget.g.props` | hold_review |
| `apps/agent/packaging/windows/setup/obj/Wizard.csproj.nuget.g.targets` | hold_review |
| `apps/agent/packaging/windows/setup/obj/project.assets.json` | hold_review |
| `apps/agent/packaging/windows/setup/obj/project.nuget.cache` | hold_review |
| `apps/agent/pyinstaller.spec.backup.20261027_114026` | hold_review |
| `apps/agent/scripts/build_installer_candidate.py` | agent |
| `apps/agent/scripts/build_native_msi_candidate.py` | agent |
| `apps/agent/scripts/build_phase2i_candidate.py` | agent |
| `apps/agent/scripts/build_setup_preview.py` | agent |
| `apps/agent/scripts/native_lab.py` | agent |
| `apps/agent/src/lingaasys_agent/diagnostics.py` | agent |
| `apps/agent/src/lingaasys_agent/installation_evidence.py` | agent |
| `apps/agent/src/lingaasys_agent/installer_backend.py` | agent |
| `apps/agent/src/lingaasys_agent/instance.py` | agent |
| `apps/agent/src/lingaasys_agent/lifecycle_backend.py` | agent |
| `apps/agent/src/lingaasys_agent/msi_execute_authorization.py` | agent |
| `apps/agent/src/lingaasys_agent/msi_lifecycle.py` | agent |
| `apps/agent/src/lingaasys_agent/msi_native_contract.py` | agent |
| `apps/agent/src/lingaasys_agent/operational_worker.py` | agent |
| `apps/agent/src/lingaasys_agent/service_installation_proof.py` | agent |
| `apps/agent/src/lingaasys_agent/setup_broker.py` | agent |
| `apps/agent/src/lingaasys_agent/setup_enrollment.py` | agent |
| `apps/agent/src/lingaasys_agent/setup_execution.py` | agent |
| `apps/agent/src/lingaasys_agent/setup_installation.py` | agent |
| `apps/agent/src/lingaasys_agent/setup_verification.py` | agent |
| `apps/agent/src/lingaasys_agent/telemetry_foundation.py` | agent |
| `apps/agent/src/lingaasys_agent/update_preflight.py` | agent |
| `apps/agent/src/lingaasys_agent/windows/setup_operations.py` | agent |
| `apps/agent/tests/native/BrokerSecuritySelfTest.cs` | agent |
| `apps/agent/tests/native/Phase2KSecuritySelfTest.cs` | agent |
| `apps/agent/tests/native/Phase2LSecuritySelfTest.cs` | agent |
| `apps/agent/tests/test_core_receipts.py` | agent |
| `apps/agent/tests/test_installation_evidence.py` | agent |
| `apps/agent/tests/test_installer_backend_phase2l.py` | agent |
| `apps/agent/tests/test_installer_build_readiness.py` | agent |
| `apps/agent/tests/test_lifecycle_backend_phase2m.py` | agent |
| `apps/agent/tests/test_msi_lifecycle_phase2j.py` | agent |
| `apps/agent/tests/test_msi_staging_phase2k.py` | agent |
| `apps/agent/tests/test_native_lab_harness.py` | agent |
| `apps/agent/tests/test_native_msi_phase2n.py` | agent |
| `apps/agent/tests/test_native_setup_phase2l.py` | agent |
| `apps/agent/tests/test_operational_worker_phase2l.py` | agent |
| `apps/agent/tests/test_phase1_diagnostics.py` | agent |
| `apps/agent/tests/test_phase2a_service.py` | agent |
| `apps/agent/tests/test_phase2g_acl.py` | agent |
| `apps/agent/tests/test_phase2g_identity.py` | agent |
| `apps/agent/tests/test_phase2i_pipeline.py` | agent |
| `apps/agent/tests/test_service_proof_phase2l.py` | agent |
| `apps/agent/tests/test_setup_execution_phase2k.py` | agent |
| `apps/agent/tests/test_setup_installation_phase2j.py` | agent |
| `apps/agent/tests/test_setup_preview.py` | agent |
| `apps/agent/tests/test_telemetry_foundation_phase2i.py` | agent |
| `apps/agent/tests/test_update_preflight_phase2i.py` | agent |
| `apps/api/app/domains/agent_artifacts/release_policy.py` | api |
| `apps/api/app/domains/installer_lifecycle/__init__.py` | api |
| `apps/api/app/domains/installer_lifecycle/models.py` | api |
| `apps/api/app/domains/installer_lifecycle/msi_authority.py` | api |
| `apps/api/app/domains/installer_lifecycle/router.py` | api |
| `apps/api/app/domains/installer_lifecycle/schemas.py` | api |
| `apps/api/app/domains/installer_lifecycle/service.py` | api |
| `apps/api/app/domains/settings/images.py` | api |
| `apps/api/migrations/versions/a2m2026112301_installer_lifecycle.py` | api |
| `apps/api/migrations/versions/a2n2026112301_native_msi_permits.py` | api |
| `apps/api/tests/agent_core_helpers.py` | api |
| `apps/api/tests/test_agent_core_workflow.py` | api |
| `apps/api/tests/test_agent_distribution_phase2c.py` | api |
| `apps/api/tests/test_agent_phase1_diagnostics.py` | api |
| `apps/api/tests/test_directory_performance.py` | api |
| `apps/api/tests/test_installer_lifecycle_phase2m.py` | api |
| `apps/api/tests/test_logo_validation.py` | api |
| `apps/api/tests/test_native_msi_authority_phase2n.py` | api |
| `apps/api/tests/test_phase8_response_security.py` | api |
| `apps/api/tests/test_release_approval_phase2i.py` | api |
| `apps/api/tests/test_removal_issuer_authority.py` | api |
| `apps/api/tests/test_setup_enrollment_integration.py` | api |
| `apps/api/tests/test_setup_phase2j_integration.py` | api |
| `apps/api/tests/test_staging_ip_security.py` | api |
| `apps/api/tests_postgres/test_40_installer_lifecycle.py` | api |
| `apps/web/public/brand/lingaasys-infinity.png` | web |
| `apps/web/public/brand/lingaasys-infinity.provenance.json` | web |
| `apps/web/public/favicon-infinity.svg` | web |
| `apps/web/public/lingaasys360_codex_assets.zip` | hold_review |
| `apps/web/src/components/DirectorySelect.tsx` | web |
| `apps/web/src/components/OrganizationLogoForm.tsx` | web |
| `apps/web/src/components/agent-downloads.css` | web |
| `apps/web/src/components/device-inventory.css` | web |
| `apps/web/src/components/directory-cards.css` | web |
| `apps/web/src/components/organization-logo.css` | web |
| `apps/web/src/components/reports-layout.css` | web |
| `apps/web/src/lib/branding.ts` | web |
| `apps/web/src/lib/report-columns.ts` | web |
| `apps/web/tests/account-settings-phase7.test.mjs` | web |
| `apps/web/tests/agent-download-integrity-phase2i.test.mjs` | web |
| `apps/web/tests/branding-fixture.mjs` | web |
| `apps/web/tests/branding.test.mjs` | web |
| `apps/web/tests/email-edit-phase7.test.mjs` | web |
| `apps/web/tests/global-search.test.mjs` | web |
| `apps/web/tests/module-completeness-phase9.test.mjs` | web |
| `apps/web/tests/report-columns-phase10.test.mjs` | web |
| `apps/web/tests/toast-accessibility.test.mjs` | web |
| `apps/web/tests/verify_account_settings_phase7_browser.py` | web |
| `apps/web/tests/verify_agent_core_integration.py` | web |
| `apps/web/tests/verify_agent_distribution_browser.py` | web |
| `apps/web/tests/verify_agent_downloads_phase2i_browser.py` | web |
| `apps/web/tests/verify_devices_phase9b_browser.py` | web |
| `apps/web/tests/verify_directory_performance_browser.py` | web |
| `apps/web/tests/verify_infinity_branding_browser.py` | web |
| `apps/web/tests/verify_logo_upload_browser.py` | web |
| `apps/web/tests/verify_module_completeness_phase9_browser.py` | web |
| `apps/web/tests/verify_phase10_auth_browser.py` | web |
| `apps/web/tests/verify_phase10_reports_browser.py` | web |
| `apps/web/tests/verify_phase10_states_browser.py` | web |
| `apps/web/tests/verify_phase10_visual_browser.py` | web |
| `apps/web/tests/verify_phase8_governance_browser.py` | web |
| `apps/web/tests/verify_search_navigation_browser.py` | web |
| `apps/web/tests/verify_staging_workflows.py` | web |
| `apps/web/tests/verify_ui_refinement_browser.py` | web |
| `apps/web/tests/verify_workflow_refinement_browser.py` | web |
| `backups/Phase1A/20261027_145110/pyinstaller.spec.current` | hold_review |
| `backups/Phase1A/20261027_145110/pyinstaller.spec.head` | hold_review |
| `backups/Phase1A/20261027_145110/test_entrypoint_routing.py.current` | hold_review |
| `backups/Phase1A/20261027_145110/test_entrypoint_routing.py.head` | hold_review |
| `deploy/docker/.env.example` | deployment |
| `deploy/docker/.env.staging-ip.example` | deployment |
| `deploy/docker/.gitignore` | deployment |
| `deploy/docker/CLIENT_TRUST.md` | deployment |
| `deploy/docker/OPERATIONS.md` | deployment |
| `deploy/docker/READINESS.md` | deployment |
| `deploy/docker/README.md` | deployment |
| `deploy/docker/STABILIZATION.md` | deployment |
| `deploy/docker/STAGING_IP_HTTPS.md` | deployment |
| `deploy/docker/VALIDATION.md` | deployment |
| `deploy/docker/backend/Dockerfile` | deployment |
| `deploy/docker/backend/entrypoint.py` | deployment |
| `deploy/docker/backend/migrate.py` | deployment |
| `deploy/docker/backend/migration_env.py` | deployment |
| `deploy/docker/backend/origin_policy.py` | deployment |
| `deploy/docker/backend/requirements.lock` | deployment |
| `deploy/docker/base-images.env` | deployment |
| `deploy/docker/build_images.py` | deployment |
| `deploy/docker/check.py` | deployment |
| `deploy/docker/compose.staging-ip.yaml` | deployment |
| `deploy/docker/compose.yaml` | deployment |
| `deploy/docker/frontend/Dockerfile` | deployment |
| `deploy/docker/frontend/nginx.conf` | deployment |
| `deploy/docker/grants.sql` | deployment |
| `deploy/docker/provision.sql` | deployment |
| `deploy/docker/proxy/Dockerfile` | deployment |
| `deploy/docker/proxy/entrypoint.sh` | deployment |
| `deploy/docker/proxy/nginx.conf.template` | deployment |
| `deploy/docker/tests/test_packaging.py` | deployment |
| `deploy/docker/tests/test_response_headers.py` | deployment |
| `deploy/docker/tests/test_runtime_layout.py` | deployment |
| `deploy/docker/tests/test_staging_ip.py` | deployment |
| `docs/account-settings-phase7.md` | documentation |
| `docs/agent-handoff-phase10.md` | documentation |
| `docs/agent-lab-msi-wix0230.md` | documentation |
| `docs/agent-phase1-stabilization.md` | documentation |
| `docs/agent-phase2a-service.md` | documentation |
| `docs/agent-phase2c-distribution.md` | documentation |
| `docs/agent-phase2d-build.md` | documentation |
| `docs/agent-phase2e-setup.md` | documentation |
| `docs/agent-phase2f-activation.md` | documentation |
| `docs/agent-phase2g-qualification.md` | documentation |
| `docs/agent-phase2h-native-lab.md` | documentation |
| `docs/agent-phase2i-v1-foundations.md` | documentation |
| `docs/agent-phase2j-installer-integration.md` | documentation |
| `docs/agent-phase2k-execution-integration.md` | documentation |
| `docs/agent-phase2m-durable-lifecycle.md` | documentation |
| `docs/agent-phase2n-native-customactions.md` | documentation |
| `docs/branding-infinity.md` | documentation |
| `docs/department-device-performance-phase5.md` | documentation |
| `docs/dependency-security-phase2.md` | documentation |
| `docs/devices-layout-phase9b.md` | documentation |
| `docs/final-ui-quality-phase10.md` | documentation |
| `docs/governance-security-phase8.md` | documentation |
| `docs/module-completeness-phase9.md` | documentation |
| `docs/search-navigation-phase4.md` | documentation |
| `docs/secure-logo-upload-phase3.md` | documentation |
| `docs/ui-accessibility-phase6.md` | documentation |

## Appendix B. Migration ancestry and model evidence

Source only: no revision was applied, stamped, queried on an operational database or runtime-qualified.

| Revision | Parent | Source |
| --- | --- | --- |
| `d1192f926481` | `None` | `apps/api/migrations/versions/d1192f926481_initial_application_schema.py` |
| `7c4f8d9a21b3` | `d1192f926481` | `apps/api/migrations/versions/7c4f8d9a21b3_product_hardening_foundation.py` |
| `a831e2d64f09` | `7c4f8d9a21b3` | `apps/api/migrations/versions/a831e2d64f09_safe_totp_reenrollment.py` |
| `b62c1f0e947a` | `a831e2d64f09` | `apps/api/migrations/versions/b62c1f0e947a_password_expiry_backfill.py` |
| `f1c4d9e7a201` | `b62c1f0e947a` | `apps/api/migrations/versions/f1c4d9e7a201_soft_delete_users.py` |
| `3e71c9d2a6b4` | `f1c4d9e7a201` | `apps/api/migrations/versions/3e71c9d2a6b4_user_email_verification.py` |
| `c82b4e916fa0` | `3e71c9d2a6b4` | `apps/api/migrations/versions/c82b4e916fa0_authentication_security_state.py` |
| `e53a7f4b2c19` | `c82b4e916fa0` | `apps/api/migrations/versions/e53a7f4b2c19_employee_identification.py` |
| `9a4e2c7d1b60` | `e53a7f4b2c19` | `apps/api/migrations/versions/9a4e2c7d1b60_user_department_assignments.py` |
| `4b7e91a0c2d3` | `9a4e2c7d1b60` | `apps/api/migrations/versions/4b7e91a0c2d3_monitoring_foundation.py` |
| `c7f31a9b2e60` | `4b7e91a0c2d3` | `apps/api/migrations/versions/c7f31a9b2e60_webauthn.py` |
| `e6b4a92f7c31` | `c7f31a9b2e60` | `apps/api/migrations/versions/e6b4a92f7c31_employee_agent_authorization.py` |
| `f4a83b29d610` | `e6b4a92f7c31` | `apps/api/migrations/versions/f4a83b29d610_administrative_delegations.py` |
| `a2m2026112301` | `f4a83b29d610` | `apps/api/migrations/versions/a2m2026112301_installer_lifecycle.py` |
| `a2n2026112301` | `a2m2026112301` | `apps/api/migrations/versions/a2n2026112301_native_msi_permits.py` |

### Declared table groups (54)

| Model source | Declared table names |
| --- | --- |
| `apps/api/app/domains/auth/webauthn_models.py` | `webauthn_credentials`, `webauthn_challenges` |
| `apps/api/app/domains/installer_lifecycle/models.py` | `installer_lifecycle_policy`, `installer_operations`, `installer_start_claims`, `installer_operation_receipts` |
| `apps/api/app/domains/installer_lifecycle/msi_authority.py` | `installer_msi_permits` |
| `apps/api/app/domains/monitoring/models.py` | `monitoring_attendance`, `monitoring_attendance_revisions`, `monitoring_observations`, `monitoring_read_authorizations`, `monitoring_private_screenshots`, `monitoring_live_view_sessions` |
| `apps/api/app/models/entities.py` | `users`, `roles`, `permissions`, `user_roles`, `user_department_assignments`, `role_permissions`, `auth_sessions`, `pending_authentications`, `totp_enrollments`, `recovery_codes`, `departments`, `employees`, `devices`, `device_assignments`, `observed_user_sessions`, `agent_enrollments`, `agent_uninstall_authorizations`, `agent_heartbeats`, `attendance_records`, `activity_events`, `application_usage`, `domain_usage`, `usb_events`, `screenshot_metadata`, `productivity_categories`, `productivity_rules`, `policies`, `policy_scopes`, `alerts`, `alert_events`, `notification_configurations`, `notification_recipients`, `audit_logs`, `system_settings`, `organization_profiles`, `application_identities`, `domain_identities`, `usage_observations`, `organization_security_states`, `administrative_delegations`, `administrative_delegation_departments` |

## Appendix C. Audit evidence and preservation

The evidence directory named above contains: `baseline-source.json`, `git-inventory.json`, `models-migrations.json`, `api-route-inventory.json`, `test-inventory.json`, `frontend-lock-versions.json`, `scoped-secret-pattern-scan.json`, `proposed-commit-scopes.json`, explicit NUL path manifests, guarded runner/source probes, `api-audit-tests.log`, `existing-security-results.json`, `qualified-api-libraries.json`, and `schema-probes/probes-final.log`/guard receipts. Source hashes and final status verification are recorded in `preservation-final.json`. No evidence file contains an exported operational secret.

Final preservation check: **all 657 original non-ignored files are SHA-256 identical**; HEAD and every prior Git status entry remain. The sole new repository path is this report (658 total non-ignored files). It is new, so no original report was overwritten or original-file backup required. Source/status evidence is in `preservation-final.json`; no rollback was performed.
